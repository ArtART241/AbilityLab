#include "SpellLabSubsystem.h"

#include "DrawDebugHelpers.h"
#include "Engine/World.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"
#include "HAL/FileManager.h"
#include "InputCoreTypes.h"
#include "Kismet/GameplayStatics.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"
#include "Misc/Paths.h"
#include "SpellInterpreter.h"

namespace
{
	constexpr double SmokeTestStartDelay = 3.0;
	constexpr double SmokeTestInterval = 2.5;
	constexpr double SmokeTestAimTime = 0.5;

	struct FSpellKey
	{
		FKey Key;
		const TCHAR* Fixture;
	};

	/** Which key casts which file from data/fixtures/valid. Add a line for more spells. */
	TArray<FSpellKey> SpellKeys()
	{
		return {
			{ EKeys::One, TEXT("bombarda") },
			{ EKeys::Two, TEXT("depulso") },
			{ EKeys::Three, TEXT("accio") },
			{ EKeys::Four, TEXT("glacius") },
			{ EKeys::Five, TEXT("wingardium_leviosa") },
			{ EKeys::Six, TEXT("incendio") },
			{ EKeys::Seven, TEXT("arresto_momentum") },
			{ EKeys::Eight, TEXT("avada_kedavra") },
			{ EKeys::Nine, TEXT("healing_field") },
		};
	}
}

bool USpellLabSubsystem::DoesSupportWorldType(const EWorldType::Type WorldType) const
{
	return WorldType == EWorldType::Game || WorldType == EWorldType::PIE;
}

void USpellLabSubsystem::OnWorldBeginPlay(UWorld& InWorld)
{
	Super::OnWorldBeginPlay(InWorld);

	FString Help = TEXT("Spell lab keys:");
	int32 Number = 1;
	for (const FSpellKey& SpellKey : SpellKeys())
	{
		Help += FString::Printf(TEXT(" %d = %s"), Number++, SpellKey.Fixture);
	}
	SpellInterpreter::Report(Help);

	if (FParse::Param(FCommandLine::Get(), TEXT("SpellSmokeTest")))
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

		TArray<FString> Files;
		IFileManager::Get().FindFiles(Files, *(SpellInterpreter::FixtureDir() / TEXT("*.json")), true, false);
		Files.Sort();
		for (const FName AimTag : { FName(TEXT("Creature")), FName(TEXT("Movable")) })
		{
			for (const FString& File : Files)
			{
				SmokeTestCasts.Add({ FPaths::GetBaseFilename(File), AimTag });
			}
		}
	}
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
	if (SmokeTestTimer < (bSmokeTestAimed ? SmokeTestAimTime : SmokeTestInterval))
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
		if (!AimSmokeTestAt(Cast.AimTag, Controller, Caster))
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
	SpellInterpreter::CastFixture(Cast.Fixture, Caster);
}

void USpellLabSubsystem::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);

	APlayerController* Controller = GetWorld()->GetFirstPlayerController();
	APawn* Caster = Controller ? Controller->GetPawn() : nullptr;
	if (!Caster)
	{
		return;
	}

	if (bSmokeTest)
	{
		TickSmokeTest(DeltaTime, Controller, Caster);
	}

	DrawDebugPoint(GetWorld(), SpellInterpreter::AimPoint(Caster), 10.f, FColor::Green, false, -1.f);

	for (const FSpellKey& SpellKey : SpellKeys())
	{
		if (Controller->WasInputKeyJustPressed(SpellKey.Key))
		{
			SpellInterpreter::CastFixture(SpellKey.Fixture, Caster);
		}
	}
}

TStatId USpellLabSubsystem::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(USpellLabSubsystem, STATGROUP_Tickables);
}
