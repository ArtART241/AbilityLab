#include "SpellLabSubsystem.h"

#include "DrawDebugHelpers.h"
#include "Engine/World.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"
#include "InputCoreTypes.h"
#include "SpellInterpreter.h"

namespace
{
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
}

void USpellLabSubsystem::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);

	const APlayerController* Controller = GetWorld()->GetFirstPlayerController();
	APawn* Caster = Controller ? Controller->GetPawn() : nullptr;
	if (!Caster)
	{
		return;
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
