#include "SpellForgeSubsystem.h"

#include "AbilityLab.h"
#include "Dom/JsonObject.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "Framework/Application/SlateApplication.h"
#include "GameFramework/GameUserSettings.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"
#include "GameFramework/PlayerStart.h"
#include "Input/Events.h"
#include "InputCoreTypes.h"
#include "InputKeyEventArgs.h"
#include "HAL/FileManager.h"
#include "HAL/IConsoleManager.h"
#include "Misc/App.h"
#include "Misc/CommandLine.h"
#include "Misc/DateTime.h"
#include "Misc/FileHelper.h"
#include "Misc/Parse.h"
#include "Misc/Paths.h"
#include "Misc/ScopeExit.h"
#include "SpellAltar.h"
#include "SpellComponents.h"
#include "SpellInterpreter.h"
#include "SpellLlmClient.h"
#include "SpellValidator.h"
#include "SSpellHud.h"
#include "UnrealClient.h"

namespace
{
	/** How close the player has to stand to use the altar. */
	constexpr double AltarReachCm = 350.0;
	/** The camera sits about 4 m behind the player, so the look ray has to reach past that. */
	constexpr double AltarLookCm = 1200.0;
	/** A description longer than this can't be meant; it also keeps the prompt inside the context. */
	constexpr int32 MaxDescriptionChars = 500;
	constexpr double StatusSeconds = 10.0;
	/** The game and the model share one GPU; uncapped, the model drops to about 3 tokens/s (CAVEATS C-32). */
	constexpr float DefaultMaxFramesPerSecond = 60.f;
	/** Seeds of the experiments: repetition n uses 42 + n (harness/run.py). */
	constexpr int64 FirstSeed = 42;

	void AppendLine(const FString& Path, const FString& Line)
	{
		FFileHelper::SaveStringToFile(Line + TEXT("\n"), *Path, FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM, &IFileManager::Get(), FILEWRITE_Append);
	}

	FString LocalNow()
	{
		return FDateTime::Now().ToString(TEXT("%Y-%m-%d %H:%M:%S.%s"));
	}

	const FLinearColor GoodColor(0.5f, 1.f, 0.5f);
	const FLinearColor BadColor(1.f, 0.55f, 0.3f);

	FKey SlotKey(int32 Slot)
	{
		static const FKey Keys[FSpellInventory::NumSlots] = { EKeys::One, EKeys::Two, EKeys::Three, EKeys::Four, EKeys::Five };
		return Keys[Slot];
	}

	FString SummaryOf(const TArray<FSpellIssue>& Issues)
	{
		TArray<FString> Lines;
		for (const FSpellIssue& Issue : Issues)
		{
			Lines.Add(FString::Printf(TEXT("%s %s at %s: %s"), *Issue.Level, *Issue.Rule, *Issue.Path, *Issue.Message));
		}
		return FString::Join(Lines, TEXT("; "));
	}
}

bool USpellForgeSubsystem::DoesSupportWorldType(const EWorldType::Type WorldType) const
{
	return WorldType == EWorldType::Game || WorldType == EWorldType::PIE;
}

bool USpellForgeSubsystem::IsTyping() const
{
	return Hud.IsValid() && Hud->IsPromptOpen();
}

TStatId USpellForgeSubsystem::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(USpellForgeSubsystem, STATGROUP_Tickables);
}

void USpellForgeSubsystem::OnWorldBeginPlay(UWorld& InWorld)
{
	Super::OnWorldBeginPlay(InWorld);

	// DECISION: set here, not in an ini. At startup the game applies UGameUserSettings::FrameRateLimit
	// over t.MaxFPS, and that value is 0 and gets saved to Saved/Config. -SpellMaxFPS=<fps> sets it for
	// a measurement (E5); 0 means no cap.
	float MaxFramesPerSecond = DefaultMaxFramesPerSecond;
	FParse::Value(FCommandLine::Get(), TEXT("SpellMaxFPS="), MaxFramesPerSecond);
	if (UGameUserSettings* Settings = GEngine->GetGameUserSettings())
	{
		Settings->SetFrameRateLimit(MaxFramesPerSecond);
	}
	GEngine->SetMaxFPS(MaxFramesPerSecond);
	ApplyDisplaySettings();

	Client = MakeShared<FSpellLlmClient>();
	SpawnAltar(InWorld);
	CreateHud(InWorld);

	if (!FSpellData::Get())
	{
		SetStatus(FString::Printf(TEXT("The game's spell data is missing in %s"), *FSpellData::Directory()), BadColor);
	}

	if (FParse::Param(FCommandLine::Get(), TEXT("SpellForgeTest")))
	{
		bTestRun = true;
		// more than five, so even if some fizzle, later ones have to replace the oldest
		TestDescriptions = {
			TEXT("A lightning bolt that hurts the first enemy it hits."),
			TEXT("Heal myself a bit."),
			TEXT("A beam that shoves whatever it touches away from me."),
			TEXT("A wall of ice in front of me that blocks projectiles for a few seconds."),
			TEXT("A fireball that explodes on impact and damages everything nearby."),
			TEXT("A glowing orb of light that follows me."),
			TEXT("Freeze the first enemy I hit."),
			TEXT("Pull an object to me."),
			TEXT("Shoot a small fire bolt forward."),
			TEXT("Heal me a lot."),
			TEXT("A stone that pushes the first enemy it hits."),
			TEXT("Teleport me a few metres forward."),
		};
	}
	bUiTest = FParse::Param(FCommandLine::Get(), TEXT("SpellUiTest"));
	StartE5();
}

void USpellForgeSubsystem::ApplyDisplaySettings()
{
	if (!FParse::Param(FCommandLine::Get(), TEXT("SpellBorderless")))
	{
		return;
	}
	// O8: borderless fullscreen at the desktop's resolution (1920x1080 on the measuring machine), VSync
	// off. Applied, not saved; the session file records what the run really got.
	UGameUserSettings* Settings = GEngine ? GEngine->GetGameUserSettings() : nullptr;
	if (!Settings)
	{
		return;
	}
	Settings->SetFullscreenMode(EWindowMode::WindowedFullscreen);
	Settings->SetScreenResolution(Settings->GetDesktopResolution());
	Settings->SetVSyncEnabled(false);
	Settings->ApplyResolutionSettings(false);
	if (IConsoleVariable* VSync = IConsoleManager::Get().FindConsoleVariable(TEXT("r.VSync")))
	{
		VSync->Set(0, ECVF_SetByCommandline);
	}
}

void USpellForgeSubsystem::Deinitialize()
{
	Client.Reset(); // cancels a running call
	E5Frames.Reset();
	if (Hud.IsValid() && HudViewport.IsValid())
	{
		HudViewport->RemoveViewportWidgetContent(Hud.ToSharedRef());
	}
	Hud.Reset();
	Super::Deinitialize();
}

void USpellForgeSubsystem::SpawnAltar(UWorld& World)
{
	// DECISION: spawned from code instead of placed in the level, for now. No binary level change,
	// and it's there in any level with a PlayerStart. To tune its spot, change the numbers below.
	FVector Location = FVector::ZeroVector;
	FRotator Rotation = FRotator::ZeroRotator;
	for (TActorIterator<APlayerStart> Start(&World); Start; ++Start)
	{
		Location = Start->GetActorLocation() + Start->GetActorForwardVector() * 500.0;
		Rotation = Start->GetActorRotation();
		break;
	}

	FHitResult Ground;
	if (World.LineTraceSingleByChannel(Ground, Location + FVector::UpVector * 300.0, Location - FVector::UpVector * 2000.0, ECC_Visibility))
	{
		Location = Ground.Location;
	}
	Location += FVector::UpVector * 50.0; // the pedestal's origin is its centre

	FActorSpawnParameters Params;
	Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	Altar = World.SpawnActor<ASpellAltar>(Location, Rotation, Params);
}

void USpellForgeSubsystem::CreateHud(UWorld& World)
{
	UGameViewportClient* Viewport = World.GetGameViewport();
	if (!Viewport || !FSlateApplication::IsInitialized())
	{
		return;
	}
	Hud = SNew(SSpellHud)
		.OnSubmitted_UObject(this, &USpellForgeSubsystem::HandlePromptSubmitted)
		.OnCancelled_UObject(this, &USpellForgeSubsystem::HandlePromptCancelled);
	Viewport->AddViewportWidgetContent(Hud.ToSharedRef(), 10);
	HudViewport = Viewport;
}

void USpellForgeSubsystem::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	// real time between frames, not game time, which a slowed-down game would stretch
	const double Now = FPlatformTime::Seconds();
	FrameTimes.Add(Now, FApp::GetDeltaTime());
	if (bE5)
	{
		if (E5Frames.IsValid())
		{
			FTCHARToUTF8 Line(*FString::Printf(TEXT("%.4f,%.3f\n"), Now, FApp::GetDeltaTime() * 1000.0));
			E5Frames->Serialize(const_cast<ANSICHAR*>(Line.Get()), Line.Length());
		}
		TickE5(Now);
	}

	APlayerController* Controller = GetWorld()->GetFirstPlayerController();
	APawn* Caster = Controller ? Controller->GetPawn() : nullptr;
	if (!Caster)
	{
		return;
	}

	const bool bPromptOpen = Hud.IsValid() && Hud->IsPromptOpen();
	const bool bLooking = !bPromptOpen && IsLookingAtAltar(Controller, Caster);

	if (!bPromptOpen)
	{
		if (bLooking && Controller->WasInputKeyJustPressed(EKeys::LeftMouseButton) && !Client->IsRunning())
		{
			OpenPrompt(Controller);
		}
		for (int32 Slot = 0; Slot < FSpellInventory::NumSlots; ++Slot)
		{
			if (Controller->WasInputKeyJustPressed(SlotKey(Slot)))
			{
				CastSlot(Slot, Caster);
			}
		}
	}

	UpdateHud(bLooking);

	if (bTestRun)
	{
		TickTestRun(DeltaTime, Caster);
	}
	if (bUiTest)
	{
		TickUiTest(DeltaTime, Controller, Caster);
	}
}

bool USpellForgeSubsystem::IsLookingAtAltar(const APlayerController* Controller, const APawn* Caster) const
{
	if (!Altar || FVector::Dist(Caster->GetActorLocation(), Altar->GetActorLocation()) > AltarReachCm)
	{
		return false;
	}
	FVector ViewLocation;
	FRotator ViewRotation;
	Controller->GetPlayerViewPoint(ViewLocation, ViewRotation);

	FHitResult Hit;
	FCollisionQueryParams Params(TEXT("SpellAltarLook"), false, Caster);
	return GetWorld()->LineTraceSingleByChannel(Hit, ViewLocation, ViewLocation + ViewRotation.Vector() * AltarLookCm, ECC_Visibility, Params)
		&& Hit.GetActor() == Altar;
}

// --- the text box ----------------------------------------------------------------------

void USpellForgeSubsystem::OpenPrompt(APlayerController* Controller)
{
	if (!Hud.IsValid())
	{
		return;
	}
	Hud->OpenPrompt();
	Controller->FlushPressedKeys(); // or a held W keeps walking
	FInputModeUIOnly Mode;
	Mode.SetWidgetToFocus(Hud->PromptFocusTarget());
	Mode.SetLockMouseToViewportBehavior(EMouseLockMode::DoNotLock);
	Controller->SetInputMode(Mode);
	Controller->SetShowMouseCursor(true);
}

void USpellForgeSubsystem::ClosePrompt()
{
	if (Hud.IsValid())
	{
		Hud->ClosePrompt();
	}
	if (APlayerController* Controller = GetWorld()->GetFirstPlayerController())
	{
		Controller->SetInputMode(FInputModeGameOnly());
		Controller->SetShowMouseCursor(false);
	}
}

void USpellForgeSubsystem::HandlePromptSubmitted(const FString& Text)
{
	ClosePrompt();
	const FString Description = Text.TrimStartAndEnd().Left(MaxDescriptionChars);
	if (!Description.IsEmpty())
	{
		BeginBuilding(Description);
	}
}

void USpellForgeSubsystem::HandlePromptCancelled()
{
	ClosePrompt();
}

// --- building a spell ------------------------------------------------------------------

void USpellForgeSubsystem::BeginBuilding(const FString& Description, int64 Seed)
{
	BuildingDescription = Description;
	BuildStartSeconds = FPlatformTime::Seconds();
	UE_LOG(LogAbilityLab, Display, TEXT("[Forge] building: %s"), *Description);

	const bool bStarted = Client->Start(Description, FSpellLlmClient::FOnFinished::CreateUObject(this, &USpellForgeSubsystem::HandleBuilt, Description), Seed);
	if (!bStarted)
	{
		SetStatus(TEXT("Can't build a spell: the game's spell data is missing."), BadColor);
	}
}

void USpellForgeSubsystem::HandleBuilt(const FSpellLlmResult& Result, FString Description)
{
	BuildingDescription.Reset();
	ON_SCOPE_EXIT
	{
		LastBuildEndSeconds = FPlatformTime::Seconds();
		if (bE5)
		{
			++E5Index;
			E5NextSeconds = LastBuildEndSeconds + E5PauseSeconds;
		}
	};

	if (!Result.bOk)
	{
		UE_LOG(LogAbilityLab, Warning, TEXT("[Forge] call failed after %.1f s: %s"), Result.TotalSeconds, *Result.Error);
		RecordMeasurement(Result, Description, TEXT("error"));
		SetStatus(Result.Error, BadColor);
		return;
	}
	UE_LOG(LogAbilityLab, Display, TEXT("[Forge] answer from %s (server %s) in %.2f s (first bytes %.2f s): %d tokens, %.0f tokens/s, prompt %d + %d cached, finish %s, reasoning %d chars"),
		*Result.Model, *Result.ServerBuild, Result.TotalSeconds, Result.FirstBytesSeconds, Result.OutputTokens, Result.TokensPerSecond, Result.PromptTokens, Result.CachedTokens, *Result.FinishReason, Result.ReasoningChars);
	UE_LOG(LogAbilityLab, Display, TEXT("[Forge] raw output: %s"), *Result.Text);

	// The game's policy for bad output (spec §7.1): use it if it is valid, else what salvage makes
	// of it, else the spell fizzles. No second try: there's no repair loop (spec §2).
	const FSpellValidation Validation = SpellValidator::Validate(Result.Text);
	TSharedPtr<FSpellJson> Program = Validation.Program;
	if (Validation.bValid)
	{
		UE_LOG(LogAbilityLab, Display, TEXT("[Forge] valid at L0-L2, can create up to %lld bodies"), Validation.PotentialBodies);
	}
	else
	{
		UE_LOG(LogAbilityLab, Display, TEXT("[Forge] failed %s: %s"), *Validation.FailedLevel, *SummaryOf(Validation.Issues));
		const FSpellSalvage Salvaged = SpellValidator::Salvage(Result.Text);
		if (!Salvaged.bValid)
		{
			UE_LOG(LogAbilityLab, Display, TEXT("[Forge] fizzled at L3: %s"), *SummaryOf(Salvaged.Issues));
			const FString Rule = Validation.Issues.IsEmpty() ? TEXT("unknown") : Validation.Issues[0].Rule;
			RecordMeasurement(Result, Description, FString::Printf(TEXT("fizzled %s %s"), *Validation.FailedLevel, *Rule));
			SetStatus(FString::Printf(TEXT("The spell fizzled (%s: %s)"), *Validation.FailedLevel, *Rule), BadColor);
			return;
		}
		UE_LOG(LogAbilityLab, Display, TEXT("[Forge] saved by L3 with %d repairs"), Salvaged.Repairs.Num());
		Program = Salvaged.Program;
	}

	RecordMeasurement(Result, Description, Validation.bValid ? TEXT("valid") : TEXT("salvaged"));

	const FString Name = Program->StringOf(TEXT("name"));
	FString Replaced;
	const int32 Slot = Inventory.Add(Name, Description, Program->ToJsonObject(), &Replaced);
	NewestSlot = Slot;
	UE_LOG(LogAbilityLab, Display, TEXT("[Forge] slot %d: %s%s"), Slot + 1, *Name, Replaced.IsEmpty() ? TEXT("") : *FString::Printf(TEXT(" (replaces %s)"), *Replaced));
	SetStatus(Replaced.IsEmpty()
		? FString::Printf(TEXT("%s is ready. Press %d to cast it."), *Name, Slot + 1)
		: FString::Printf(TEXT("%s is ready. Press %d to cast it. It replaces %s, the oldest spell."), *Name, Slot + 1, *Replaced), GoodColor);
}

void USpellForgeSubsystem::RecordMeasurement(const FSpellLlmResult& Result, const FString& Description, const FString& Verdict) const
{
	const double End = FPlatformTime::Seconds();
	const double Length = End - BuildStartSeconds;
	const FSpellFrameSummary During = FrameTimes.Summarize(BuildStartSeconds, End);
	// the same stretch of time just before, as far as it was recorded and not further back than the
	// previous spell's end: what the game did without the model
	const double BeforeStart = FMath::Max(BuildStartSeconds - Length, LastBuildEndSeconds);
	const FSpellFrameSummary Before = FrameTimes.Summarize(BeforeStart, BuildStartSeconds);

	const IConsoleVariable* MaxFps = IConsoleManager::Get().FindConsoleVariable(TEXT("t.MaxFPS"));
	const float FrameCap = MaxFps ? MaxFps->GetFloat() : -1.f;
	FIntPoint Window(0, 0);
	if (GEngine && GEngine->GameViewport && GEngine->GameViewport->Viewport)
	{
		Window = GEngine->GameViewport->Viewport->GetSizeXY();
	}
	const bool bRenders = FApp::CanEverRender();

	UE_LOG(LogAbilityLab, Display, TEXT("[Forge] frames while building: %s"), *During.ToString());
	UE_LOG(LogAbilityLab, Display, TEXT("[Forge] frames just before: %s (frame cap %.0f, window %dx%d%s)"),
		*Before.ToString(), FrameCap, Window.X, Window.Y, bRenders ? TEXT("") : TEXT(", not rendering"));

	// DECISION: one CSV row per spell next to the logs, so FF1 numbers can be read without parsing log lines.
	// Local time, to line up with scripts/log-gpu.ps1, which nvidia-smi stamps in local time too.
	const auto Quote = [](FString Text) { return TEXT("\"") + Text.Replace(TEXT("\""), TEXT("\"\"")) + TEXT("\""); };
	const auto Frames = [](const FSpellFrameSummary& S)
	{
		return FString::Printf(TEXT("%d,%.2f,%.2f,%.2f,%.2f,%.2f,%d"), S.Frames, S.MeanFps, S.P50Ms, S.P95Ms, S.P99Ms, S.MaxMs, S.SlowFrames);
	};
	const FString Header = TEXT("local_time,model,server_build,description,verdict,total_s,first_bytes_s,output_tokens,tokens_per_s,prompt_tokens,cached_tokens,finish,")
		TEXT("frame_cap,window_x,window_y,renders,")
		TEXT("frames,fps,p50_ms,p95_ms,p99_ms,max_ms,slow_frames,")
		TEXT("before_frames,before_fps,before_p50_ms,before_p95_ms,before_p99_ms,before_max_ms,before_slow_frames");
	const FString Fields = FString::Printf(TEXT("%s,%s,%s,%s,%s,%.3f,%.3f,%d,%.2f,%d,%d,%s,%.0f,%d,%d,%d,%s,%s"),
		*LocalNow(), *Quote(Result.Model), *Quote(Result.ServerBuild), *Quote(Description), *Quote(Verdict),
		Result.TotalSeconds, Result.FirstBytesSeconds, Result.OutputTokens, Result.TokensPerSecond, Result.PromptTokens, Result.CachedTokens, *Quote(Result.FinishReason),
		FrameCap, Window.X, Window.Y, bRenders ? 1 : 0, *Frames(During), *Frames(Before));

	if (bE5 && E5Queue.IsValidIndex(E5Index))
	{
		// E5: which description and repetition, the seed, and the stretches in the frames file's clock,
		// so the analysis can cut every frame out of <label>-frames.csv; the raw output for the checklist.
		const FE5Item& Item = E5Queue[E5Index];
		const FString Path = E5Out / (E5Label + TEXT("-spells.csv"));
		if (!FPaths::FileExists(Path))
		{
			AppendLine(Path, TEXT("label,description_id,level,repetition,seed,build_start_s,build_end_s,before_start_s,") + Header + TEXT(",output"));
		}
		AppendLine(Path, FString::Printf(TEXT("%s,%s,%d,%d,%lld,%.4f,%.4f,%.4f,%s,%s"), *Quote(E5Label), *Quote(Item.Id), Item.Level, Item.Repetition,
			FirstSeed + Item.Repetition, BuildStartSeconds, End, BeforeStart, *Fields, *Quote(Result.Text)));
		return;
	}

	const FString Path = FPaths::ProjectSavedDir() / TEXT("SpellMeasurements.csv");
	if (!FPaths::FileExists(Path))
	{
		AppendLine(Path, Header);
	}
	AppendLine(Path, Fields);
}

void USpellForgeSubsystem::CastSlot(int32 Slot, APawn* Caster)
{
	const FSpellInventory::FEntry* Entry = Inventory.Get(Slot);
	if (!Entry)
	{
		SetStatus(FString::Printf(TEXT("Slot %d is empty. Write a spell at the altar."), Slot + 1), BadColor);
		return;
	}
	UE_LOG(LogAbilityLab, Display, TEXT("[Forge] casting slot %d: %s"), Slot + 1, *Entry->Name);
	SpellInterpreter::CastNamed(Entry->Program, Entry->Name, Caster);
}

// --- HUD -------------------------------------------------------------------------------

void USpellForgeSubsystem::SetStatus(const FString& Text, const FLinearColor& Color)
{
	Status = Text;
	StatusColor = Color;
	StatusUntil = FPlatformTime::Seconds() + StatusSeconds;
}

void USpellForgeSubsystem::UpdateHud(bool bLookingAtAltar)
{
	if (!Hud.IsValid())
	{
		return;
	}
	FSpellHudView View;
	if (bLookingAtAltar)
	{
		View.Hint = FText::FromString(Client->IsRunning() ? TEXT("The altar is busy with your last spell") : TEXT("Click to write a spell"));
	}
	if (FPlatformTime::Seconds() < StatusUntil)
	{
		View.Status = FText::FromString(Status);
		View.StatusColor = StatusColor;
	}
	View.bBuilding = Client->IsRunning();
	if (View.bBuilding)
	{
		View.Progress = Client->Progress();
		View.ProgressLabel = FText::FromString(FString::Printf(TEXT("Building \"%s\"  (about %d tokens, %.1f s)"), *BuildingDescription.Left(60), Client->ApproximateTokens(), Client->ElapsedSeconds()));
	}
	for (int32 Slot = 0; Slot < FSpellInventory::NumSlots; ++Slot)
	{
		const FSpellInventory::FEntry* Entry = Inventory.Get(Slot);
		View.bSlotFilled[Slot] = Entry != nullptr;
		View.SlotNames[Slot] = Entry ? FText::FromString(Entry->Name) : FText::GetEmpty();
	}
	View.NewestSlot = NewestSlot;
	const APlayerController* Controller = GetWorld()->GetFirstPlayerController();
	if (const USpellHealthComponent* Health = USpellHealthComponent::Of(Controller ? Controller->GetPawn() : nullptr))
	{
		View.Health = Health->GetHealth();
		View.MaxHealth = Health->GetMaxHealth();
		View.HitFlash = Health->HitFlash();
	}
	Hud->SetView(View);
}

// --- test run --------------------------------------------------------------------------

void USpellForgeSubsystem::TickTestRun(float DeltaTime, APawn* Caster)
{
	if (Client->IsRunning())
	{
		return;
	}
	TestTimer += DeltaTime;
	if (TestTimer < 1.0)
	{
		return;
	}
	TestTimer = 0.0;

	if (!TestDescriptions.IsEmpty())
	{
		BeginBuilding(TestDescriptions[0]);
		TestDescriptions.RemoveAt(0);
	}
	else if (TestNextCast < FSpellInventory::NumSlots)
	{
		CastSlot(TestNextCast++, Caster);
	}
	else
	{
		UE_LOG(LogAbilityLab, Display, TEXT("[Forge] test run done"));
		FPlatformMisc::RequestExit(false);
		bTestRun = false;
	}
}

// --- E5: the unattended run in the game ------------------------------------------------

void USpellForgeSubsystem::StartE5()
{
	const TCHAR* CommandLine = FCommandLine::Get();
	if (!FParse::Value(CommandLine, TEXT("SpellE5Out="), E5Out) || !FParse::Value(CommandLine, TEXT("SpellE5Label="), E5Label))
	{
		return;
	}
	bE5 = true;
	FString File;
	int32 Repetitions = 3;
	FParse::Value(CommandLine, TEXT("SpellE5="), File);
	FParse::Value(CommandLine, TEXT("SpellE5Reps="), Repetitions);
	FParse::Value(CommandLine, TEXT("SpellE5Pause="), E5PauseSeconds);
	FParse::Value(CommandLine, TEXT("SpellE5Warmup="), E5WarmupSeconds);
	FParse::Value(CommandLine, TEXT("SpellE5Idle="), E5IdleSeconds);
	IFileManager::Get().MakeDirectory(*E5Out, true);

	if (E5IdleSeconds <= 0.0)
	{
		TArray<FString> Lines;
		if (!FFileHelper::LoadFileToStringArray(Lines, *File))
		{
			FinishE5(FString::Printf(TEXT("can't read the descriptions in %s"), *File));
			return;
		}
		TArray<FE5Item> Items;
		for (const FString& Line : Lines)
		{
			TArray<FString> Parts;
			Line.ParseIntoArray(Parts, TEXT("\t"), false);
			if (Parts.Num() == 3 && !Parts[0].StartsWith(TEXT("#")))
			{
				Items.Add({ Parts[0], FCString::Atoi(*Parts[1]), Parts[2].TrimStartAndEnd(), 0 });
			}
		}
		if (Items.IsEmpty())
		{
			FinishE5(FString::Printf(TEXT("no descriptions in %s"), *File));
			return;
		}
		// all descriptions once before the next round: no two calls in a row share the whole prompt,
		// so the prompt cache only ever holds the fixed part, as for a player
		for (int32 Repetition = 0; Repetition < Repetitions; ++Repetition)
		{
			for (FE5Item Item : Items)
			{
				Item.Repetition = Repetition;
				E5Queue.Add(Item);
			}
		}
	}

	E5Frames.Reset(IFileManager::Get().CreateFileWriter(*(E5Out / (E5Label + TEXT("-frames.csv")))));
	if (E5Frames.IsValid())
	{
		const ANSICHAR Header[] = "t_s,frame_ms\n";
		E5Frames->Serialize(const_cast<ANSICHAR*>(Header), sizeof(Header) - 1);
	}
	E5StartSeconds = FPlatformTime::Seconds();
	WriteE5Session(TEXT("label"), E5Label);
	WriteE5Session(TEXT("command_line"), CommandLine);
	WriteE5Session(TEXT("started_local"), LocalNow());
	WriteE5Session(TEXT("started_s"), FString::Printf(TEXT("%.4f"), E5StartSeconds));
	WriteE5Session(TEXT("kind"), E5IdleSeconds > 0.0 ? TEXT("idle") : TEXT("spells"));
	WriteE5Session(TEXT("spells"), FString::FromInt(E5Queue.Num()));
	UE_LOG(LogAbilityLab, Display, TEXT("[E5] %s: %s, warming up for %.0f s"), *E5Label,
		E5IdleSeconds > 0.0 ? *FString::Printf(TEXT("idle for %.0f s"), E5IdleSeconds) : *FString::Printf(TEXT("%d spells"), E5Queue.Num()), E5WarmupSeconds);
}

void USpellForgeSubsystem::TickE5(double Now)
{
	if (E5MeasureSeconds == 0.0)
	{
		if (Now - E5StartSeconds < E5WarmupSeconds)
		{
			return;
		}
		E5MeasureSeconds = Now;
		E5NextSeconds = Now;
		// what the run really got, after the engine applied the command line
		const IConsoleVariable* MaxFps = IConsoleManager::Get().FindConsoleVariable(TEXT("t.MaxFPS"));
		const IConsoleVariable* VSync = IConsoleManager::Get().FindConsoleVariable(TEXT("r.VSync"));
		FIntPoint Window(0, 0);
		if (GEngine && GEngine->GameViewport && GEngine->GameViewport->Viewport)
		{
			Window = GEngine->GameViewport->Viewport->GetSizeXY();
		}
		const UGameUserSettings* Settings = GEngine ? GEngine->GetGameUserSettings() : nullptr;
		WriteE5Session(TEXT("measure_start_local"), LocalNow());
		WriteE5Session(TEXT("measure_start_s"), FString::Printf(TEXT("%.4f"), Now));
		WriteE5Session(TEXT("frame_cap"), MaxFps ? FString::Printf(TEXT("%.0f"), MaxFps->GetFloat()) : TEXT("unknown"));
		WriteE5Session(TEXT("vsync"), VSync ? FString::FromInt(VSync->GetInt()) : TEXT("unknown"));
		WriteE5Session(TEXT("window"), FString::Printf(TEXT("%dx%d"), Window.X, Window.Y));
		// 0 fullscreen, 1 borderless (windowed fullscreen), 2 windowed
		WriteE5Session(TEXT("window_mode"), Settings ? FString::FromInt(static_cast<int32>(Settings->GetFullscreenMode())) : TEXT("unknown"));
		UE_LOG(LogAbilityLab, Display, TEXT("[E5] measuring"));
		return;
	}

	if (E5IdleSeconds > 0.0)
	{
		if (Now - E5MeasureSeconds >= E5IdleSeconds)
		{
			FinishE5(TEXT("baseline done"));
		}
		return;
	}
	if (Client->IsRunning() || Now < E5NextSeconds)
	{
		return;
	}
	if (!E5Queue.IsValidIndex(E5Index))
	{
		FinishE5(TEXT("all spells done"));
		return;
	}
	const FE5Item& Item = E5Queue[E5Index];
	UE_LOG(LogAbilityLab, Display, TEXT("[E5] spell %d of %d: %s, repetition %d"), E5Index + 1, E5Queue.Num(), *Item.Id, Item.Repetition);
	BeginBuilding(Item.Description, FirstSeed + Item.Repetition);
	if (!Client->IsRunning())
	{
		FinishE5(TEXT("couldn't start a spell: the game's spell data is missing"));
	}
}

void USpellForgeSubsystem::FinishE5(const FString& Why)
{
	UE_LOG(LogAbilityLab, Display, TEXT("[E5] %s: %s"), *E5Label, *Why);
	WriteE5Session(TEXT("end_local"), LocalNow());
	WriteE5Session(TEXT("end_s"), FString::Printf(TEXT("%.4f"), FPlatformTime::Seconds()));
	WriteE5Session(TEXT("end_reason"), Why);
	E5Frames.Reset(); // flushes and closes the file
	bE5 = false;
	FPlatformMisc::RequestExit(false);
}

void USpellForgeSubsystem::WriteE5Session(const TCHAR* Key, const FString& Value) const
{
	const FString Path = E5Out / (E5Label + TEXT("-session.csv"));
	if (!FPaths::FileExists(Path))
	{
		AppendLine(Path, TEXT("key,value"));
	}
	AppendLine(Path, FString(Key) + TEXT(",\"") + Value.Replace(TEXT("\""), TEXT("\"\"")) + TEXT("\""));
}

void USpellForgeSubsystem::UiTestScreenshot(const TCHAR* Name) const
{
	FScreenshotRequest::RequestScreenshot(FPaths::ProjectSavedDir() / TEXT("SpellUiTest") / Name, true, false);
	UE_LOG(LogAbilityLab, Display, TEXT("[UiTest] screenshot %s"), Name);
}

void USpellForgeSubsystem::TickUiTest(float DeltaTime, APlayerController* Controller, APawn* Caster)
{
	const auto PressKey = [Controller](const FKey& Key, EInputEvent Event)
	{
		Controller->InputKey(FInputKeyEventArgs::CreateSimulated(Key, Event, Event == IE_Pressed ? 1.f : 0.f));
	};
	const auto SendSlateKey = [](const FKey& Key, TCHAR Character)
	{
		FSlateApplication& Slate = FSlateApplication::Get();
		const FModifierKeysState NoModifiers;
		Slate.ProcessKeyDownEvent(FKeyEvent(Key, NoModifiers, 0u, false, Character, 0u));
		if (Character != 0)
		{
			Slate.ProcessKeyCharEvent(FCharacterEvent(Character, NoModifiers, 0u, false));
		}
	};
	const auto Check = [](const TCHAR* What, bool bPassed)
	{
		UE_LOG(LogAbilityLab, Display, TEXT("[UiTest] %s: %s"), bPassed ? TEXT("PASS") : TEXT("FAIL"), What);
	};

	UiTestTimer += DeltaTime;
	if (Client->IsRunning())
	{
		++UiTestBuildFrames;
		UiTestLongestFrame = FMath::Max(UiTestLongestFrame, DeltaTime);
	}

	constexpr double StepSeconds = 1.0;
	const bool bPromptOpen = Hud.IsValid() && Hud->IsPromptOpen();
	switch (UiTestStep)
	{
	case 0: // the level has to settle, then stand in front of the altar and look at it
		if (UiTestTimer > 4.0 && Altar)
		{
			const FVector Target = Altar->GetActorLocation() + FVector::UpVector * 40.0;
			const FVector Away = (Caster->GetActorLocation() - Target).GetSafeNormal2D(UE_SMALL_NUMBER, -FVector::ForwardVector);
			Caster->TeleportTo(Target + Away * 230.0 + FVector::UpVector * 60.0, Caster->GetActorRotation());
			Controller->SetControlRotation((Target - Caster->GetActorLocation()).Rotation());
			UiTestTimer = 0.0;
			++UiTestStep;
		}
		break;
	case 1:
		if (UiTestTimer > StepSeconds)
		{
			Check(TEXT("the player sees the altar's hint"), IsLookingAtAltar(Controller, Caster));
			UiTestScreenshot(TEXT("1_altar_hint"));
			UiTestTimer = 0.0;
			++UiTestStep;
		}
		break;
	case 2:
		if (UiTestTimer > StepSeconds)
		{
			PressKey(EKeys::LeftMouseButton, IE_Pressed);
			UiTestTimer = 0.0;
			++UiTestStep;
		}
		break;
	case 3:
		if (UiTestTimer > 0.2)
		{
			PressKey(EKeys::LeftMouseButton, IE_Released);
			UiTestTimer = 0.0;
			++UiTestStep;
		}
		break;
	case 4:
		if (UiTestTimer > StepSeconds)
		{
			Check(TEXT("a click on the altar opens the text box"), bPromptOpen);
			for (const TCHAR Character : FString(TEXT("A frost bolt that freezes the first enemy it hits")))
			{
				SendSlateKey(EKeys::Invalid, Character);
			}
			UiTestTimer = 0.0;
			++UiTestStep;
		}
		break;
	case 5:
		if (UiTestTimer > StepSeconds)
		{
			UiTestScreenshot(TEXT("2_typing"));
			UiTestTimer = 0.0;
			++UiTestStep;
		}
		break;
	case 6:
		if (UiTestTimer > StepSeconds)
		{
			SendSlateKey(EKeys::Enter, TEXT('\r'));
			UiTestTimer = 0.0;
			++UiTestStep;
		}
		break;
	case 7:
		if (UiTestTimer > 0.2)
		{
			Check(TEXT("Enter closes the text box"), !bPromptOpen);
			Check(TEXT("Enter starts building"), Client->IsRunning());
			UiTestTimer = 0.0;
			++UiTestStep;
		}
		break;
	case 8:
		if (Client->Progress() > 0.3f)
		{
			UiTestScreenshot(TEXT("3_building"));
			++UiTestStep;
		}
		else if (!Client->IsRunning())
		{
			++UiTestStep;
		}
		break;
	case 9:
		if (!Client->IsRunning())
		{
			UE_LOG(LogAbilityLab, Display, TEXT("[UiTest] while building: %d frames, the longest %.0f ms"), UiTestBuildFrames, UiTestLongestFrame * 1000.f);
			Check(TEXT("the spell is in slot 1"), Inventory.Get(0) != nullptr);
			UiTestTimer = 0.0;
			++UiTestStep;
		}
		break;
	case 10:
		if (UiTestTimer > StepSeconds)
		{
			UiTestScreenshot(TEXT("4_slot_filled"));
			PressKey(EKeys::One, IE_Pressed);
			UiTestTimer = 0.0;
			++UiTestStep;
		}
		break;
	case 11:
		if (UiTestTimer > 0.2)
		{
			PressKey(EKeys::One, IE_Released);
			UiTestScreenshot(TEXT("5_cast"));
			PressKey(EKeys::LeftMouseButton, IE_Pressed); // the second time: Esc instead of Enter
			UiTestTimer = 0.0;
			++UiTestStep;
		}
		break;
	case 12:
		if (UiTestTimer > 0.2)
		{
			PressKey(EKeys::LeftMouseButton, IE_Released);
			UiTestTimer = 0.0;
			++UiTestStep;
		}
		break;
	case 13:
		if (UiTestTimer > StepSeconds)
		{
			Check(TEXT("a second click opens the text box again"), bPromptOpen);
			SendSlateKey(EKeys::Escape, 0);
			UiTestTimer = 0.0;
			++UiTestStep;
		}
		break;
	case 14:
		if (UiTestTimer > 0.2)
		{
			Check(TEXT("Esc closes the text box"), !bPromptOpen);
			Check(TEXT("Esc doesn't start anything"), !Client->IsRunning());
			UiTestScreenshot(TEXT("6_after_esc"));
			UiTestTimer = 0.0;
			++UiTestStep;
		}
		break;
	default:
		if (UiTestTimer > StepSeconds)
		{
			UE_LOG(LogAbilityLab, Display, TEXT("[UiTest] done"));
			FPlatformMisc::RequestExit(false);
			bUiTest = false;
		}
		break;
	}
}
