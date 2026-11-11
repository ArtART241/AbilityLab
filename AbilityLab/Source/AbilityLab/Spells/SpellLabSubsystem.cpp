#include "SpellLabSubsystem.h"

#include "DrawDebugHelpers.h"
#include "Dom/JsonObject.h"
#include "Engine/World.h"
#include "GameFramework/GameModeBase.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"
#include "GameFramework/SpringArmComponent.h"
#include "HAL/FileManager.h"
#include "Kismet/GameplayStatics.h"
#include "Misc/CommandLine.h"
#include "Misc/FileHelper.h"
#include "Misc/Parse.h"
#include "Misc/Paths.h"
#include "EngineUtils.h"
#include "SpellAttacker.h"
#include "SpellBody.h"
#include "SpellComponents.h"
#include "SpellInterpreter.h"
#include "SpellProjectile.h"
#include "SpellValidator.h"

namespace
{
	constexpr double SmokeTestStartDelay = 3.0;
	constexpr double SmokeTestInterval = 2.5;
	constexpr double SmokeTestAimTime = 0.5;
	constexpr double SmokeCorpusInterval = 0.4;
	constexpr double SmokeCorpusAimTime = 0.1;
	/** v0.3.1: the engine caps live bodies at 32 per caster, so the corpus clears what earlier casts left once this many are alive */
	constexpr int32 SmokeCorpusClearAt = 16;
}

bool USpellLabSubsystem::DoesSupportWorldType(const EWorldType::Type WorldType) const
{
	return WorldType == EWorldType::Game || WorldType == EWorldType::PIE;
}

void USpellLabSubsystem::OnWorldBeginPlay(UWorld& InWorld)
{
	Super::OnWorldBeginPlay(InWorld);

	// something that shoots at the player, for spells that react to attacks (also console: Spell.Attacker)
	if (FParse::Param(FCommandLine::Get(), TEXT("SpellAttacker")))
	{
		ASpellAttacker::SpawnInto(&InWorld);
	}

	bSmokeCorpus = FParse::Param(FCommandLine::Get(), TEXT("SpellSmokeCorpus"));
	if (FParse::Param(FCommandLine::Get(), TEXT("SpellSmokeTest")) || bSmokeCorpus)
	{
		bSmokeTest = true;
		SmokeTestTimer = -SmokeTestStartDelay;

		// so that Healing Field's `Ally` and `Enemy` filters have something to find
		TArray<AActor*> Actors;
		UGameplayStatics::GetAllActorsWithTag(&InWorld, TEXT("Creature"), Actors);
		for (AActor* Actor : Actors)
		{
			Actor->Tags.AddUnique(TEXT("Enemy"));
		}
		Actors.Reset();
		UGameplayStatics::GetAllActorsWithTag(&InWorld, TEXT("Movable"), Actors);
		for (AActor* Actor : Actors)
		{
			Actor->Tags.AddUnique(TEXT("Ally"));
		}

		if (bSmokeCorpus)
		{
			QueueCorpus();
		}
		else
		{
			QueueFixtures(InWorld);
		}
	}
}

void USpellLabSubsystem::QueueFixtures(UWorld& World)
{
	TArray<FString> Files;
	IFileManager::Get().FindFiles(Files, *(SpellInterpreter::FixtureDir() / TEXT("*.json")), true, false);
	Files.Sort();

	// the spells that break the boxes go last, or the others have nothing left to aim at
	const TArray<FString> Rough = { TEXT("black_hole.json"), TEXT("bombarda.json"), TEXT("bouncing_orb.json"),
		TEXT("healing_field.json"), TEXT("incendio.json"), TEXT("orbiting_blades.json") };
	Files.StableSort([&Rough](const FString& A, const FString& B)
	{
		return !Rough.Contains(A) && Rough.Contains(B);
	});

	// -SpellSmokeOnly=<fixture> tests just that one, in a fresh level
	FString Only;
	if (FParse::Value(FCommandLine::Get(), TEXT("SpellSmokeOnly="), Only))
	{
		Files = { Only + TEXT(".json") };
	}

	for (const FName AimTag : { FName(TEXT("Movable")), FName(TEXT("Creature")) })
	{
		for (const FString& File : Files)
		{
			const FString Fixture = FPaths::GetBaseFilename(File);
			SmokeTestCasts.Add({ Fixture, AimTag, nullptr });
			if (Fixture == TEXT("teleport_beacon"))
			{
				SmokeTestCasts.Add({ Fixture, AimTag, nullptr }); // the second cast is the recast
			}
		}
	}
}

void USpellLabSubsystem::QueueCorpus()
{
	TArray<FString> Lines;
	const FString Path = FPaths::ConvertRelativePathToFull(FPaths::Combine(FPaths::ProjectDir(), TEXT("../data/validator_parity.jsonl")));
	FFileHelper::LoadFileToStringArray(Lines, *Path);

	for (int32 Index = 0; Index < Lines.Num(); ++Index)
	{
		FString Error;
		const TSharedPtr<FSpellJson> Record = FSpellJson::Parse(Lines[Index], Error);
		const FSpellJson* Text = Record ? Record->Find(TEXT("text")) : nullptr;
		if (!Text)
		{
			continue;
		}
		// what the game would accept: valid, or valid after salvage
		const FSpellValidation Validation = SpellValidator::Validate(Text->String);
		TSharedPtr<FSpellJson> Program = Validation.bValid ? Validation.Program : nullptr;
		if (!Program)
		{
			const FSpellSalvage Salvaged = SpellValidator::Salvage(Text->String);
			Program = Salvaged.bValid ? Salvaged.Program : nullptr;
		}
		if (Program)
		{
			SmokeTestCasts.Add({ FString::Printf(TEXT("line %d: %s"), Index + 1, *Program->StringOf(TEXT("name"))),
				Index % 2 ? FName(TEXT("Creature")) : FName(TEXT("Movable")), Program->ToJsonObject() });
		}
	}
	SpellInterpreter::Report(FString::Printf(TEXT("smoke corpus: %d programs"), SmokeTestCasts.Num()));
}

bool USpellLabSubsystem::AimSmokeTestAt(FName Tag, APlayerController* Controller, APawn* Caster)
{
	TArray<AActor*> Targets;
	UGameplayStatics::GetAllActorsWithTag(GetWorld(), Tag, Targets);
	if (Targets.IsEmpty())
	{
		return false;
	}

	const FVector TargetLocation = Targets[0]->GetActorLocation() + FVector::UpVector * 50.0;
	FVector Away = Caster->GetActorLocation() - TargetLocation;
	Away.Z = 0.0;
	const FVector Stand = TargetLocation + Away.GetSafeNormal(UE_SMALL_NUMBER, -FVector::ForwardVector) * 400.0 + FVector::UpVector * 50.0;
	Caster->TeleportTo(Stand, Caster->GetActorRotation());
	Controller->SetControlRotation((TargetLocation - Caster->GetActorLocation()).Rotation());
	return true;
}

void USpellLabSubsystem::TickSmokeTest(float DeltaTime, APlayerController* Controller, APawn* Caster)
{
	SmokeTestTimer += DeltaTime;
	const double Interval = bSmokeCorpus ? SmokeCorpusInterval : SmokeTestInterval;
	const double AimTime = bSmokeCorpus ? SmokeCorpusAimTime : SmokeTestAimTime;
	if (SmokeTestTimer < (bSmokeTestAimed ? AimTime : Interval))
	{
		return;
	}
	SmokeTestTimer = 0.0;

	if (SmokeTestCasts.IsEmpty())
	{
		SpellInterpreter::Report(TEXT("smoke test done"));
		FPlatformMisc::RequestExit(false);
		bSmokeTest = false;
		return;
	}

	const FSmokeTestCast Cast = SmokeTestCasts[0];
	if (!bSmokeTestAimed)
	{
		// the camera only follows on the next frames, so aim first and cast a moment later
		bSmokeTestAimed = true;
		// the corpus casts anyway: it is about crashes, and it soon runs out of targets
		if (!AimSmokeTestAt(Cast.AimTag, Controller, Caster) && !bSmokeCorpus)
		{
			SpellInterpreter::Report(FString::Printf(TEXT("--- smoke test: %s skipped, nothing tagged %s left"), *Cast.Fixture, *Cast.AimTag.ToString()));
			SmokeTestCasts.RemoveAt(0);
			bSmokeTestAimed = false;
		}
		return;
	}

	bSmokeTestAimed = false;
	SmokeTestCasts.RemoveAt(0);
	SpellInterpreter::Report(FString::Printf(TEXT("--- smoke test: %s, aimed at %s"), *Cast.Fixture, *Cast.AimTag.ToString()));
	if (bSmokeCorpus && USpellTriggerComponent::LiveBodiesOf(Caster) >= SmokeCorpusClearAt)
	{
		// DECISION: otherwise leftovers fill the budget and later programs are never created, so never tested.
		// Clearing at half the budget keeps lasting bodies alive for a few casts and leaves every program room.
		int32 Cleared = 0;
		for (TActorIterator<ASpellBody> It(GetWorld()); It; ++It) { It->Destroy(); ++Cleared; }
		for (TActorIterator<ASpellProjectile> It(GetWorld()); It; ++It) { It->Destroy(); ++Cleared; }
		SpellInterpreter::Report(FString::Printf(TEXT("smoke corpus: %d leftover bodies cleared"), Cleared));
	}
	if (Cast.Program)
	{
		SpellInterpreter::CastNamed(Cast.Program, Cast.Fixture, Caster);
	}
	else
	{
		SpellInterpreter::CastFixture(Cast.Fixture, Caster);
	}
}

void USpellLabSubsystem::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);

	APlayerController* Controller = GetWorld()->GetFirstPlayerController();
	APawn* Caster = Controller ? Controller->GetPawn() : nullptr;
	if (!Caster)
	{
		// a program can throw the player out of the world or kill them; the test has to go on
		if (bSmokeTest && Controller)
		{
			if (AGameModeBase* GameMode = GetWorld()->GetAuthGameMode())
			{
				GameMode->RestartPlayer(Controller);
			}
		}
		return;
	}

	// play test 08.11.: attacks on the player went nowhere, there was nothing to defend
	USpellHealthComponent::AddTo(Caster);

	if (bSmokeTest)
	{
		TickSmokeTest(DeltaTime, Controller, Caster);
	}
	else if (CameraSetFor.Get() != Caster)
	{
		// DECISION (Artem, 08.11.): an over-the-shoulder camera, so the character doesn't hide what the
		// crosshair points at. Set on the spring arm at runtime instead of in the binary character
		// Blueprint. Not in the smoke tests: they aim from the character's position.
		if (USpringArmComponent* Boom = Caster->FindComponentByClass<USpringArmComponent>())
		{
			Boom->SocketOffset = FVector(0.0, 70.0, 50.0);
		}
		CameraSetFor = Caster;
	}

	DrawDebugPoint(GetWorld(), SpellInterpreter::AimPoint(Caster), 10.f, FColor::Green, false, -1.f);
}

TStatId USpellLabSubsystem::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(USpellLabSubsystem, STATGROUP_Tickables);
}
