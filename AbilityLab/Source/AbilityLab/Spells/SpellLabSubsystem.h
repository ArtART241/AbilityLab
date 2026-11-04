#pragma once

#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "SpellLabSubsystem.generated.h"

/**
 *  Test tool for the spell lab: casts fixtures with the number keys and marks
 *  the aim point. Exists in every running game and touches no template classes.
 */
UCLASS()
class USpellLabSubsystem : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:

	virtual void OnWorldBeginPlay(UWorld& InWorld) override;
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;

protected:

	/** Only running games, not the editor's level or asset previews */
	virtual bool DoesSupportWorldType(const EWorldType::Type WorldType) const override;

private:

	/**
	 *  With -SpellSmokeTest: casts every fixture one after the other, once aimed at a creature
	 *  and once at a movable object, then quits. Results end up in the log.
	 */
	void TickSmokeTest(float DeltaTime, APlayerController* Controller, APawn* Caster);

	/** Puts the caster 4 m from an actor with this tag, looking at it. False if there is none left. */
	bool AimSmokeTestAt(FName Tag, APlayerController* Controller, APawn* Caster);

	struct FSmokeTestCast
	{
		FString Fixture;
		FName AimTag;
	};
	TArray<FSmokeTestCast> SmokeTestCasts;
	bool bSmokeTest = false;
	bool bSmokeTestAimed = false;
	double SmokeTestTimer = 0.0;
};
