#pragma once

#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "SpellLabSubsystem.generated.h"

class APawn;
class FJsonObject;

/**
 *  Test tool for the spell lab: marks the aim point and runs the headless smoke tests.
 *  Exists in every running game and touches no template classes. What the player uses
 *  to build and cast spells is in USpellForgeSubsystem.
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
	 *  With -SpellSmokeCorpus: the same for every usable program in data/validator_parity.jsonl,
	 *  to see whether anything the validator lets through can crash the interpreter.
	 */
	void TickSmokeTest(float DeltaTime, APlayerController* Controller, APawn* Caster);

	/** Puts the caster 4 m from an actor with this tag, looking at it. False if there is none left. */
	bool AimSmokeTestAt(FName Tag, APlayerController* Controller, APawn* Caster);

	void QueueFixtures(UWorld& World);
	void QueueCorpus();

	struct FSmokeTestCast
	{
		FString Fixture;
		FName AimTag;
		/** From the corpus; fixtures are loaded by name. */
		TSharedPtr<FJsonObject> Program;
	};
	TArray<FSmokeTestCast> SmokeTestCasts;
	bool bSmokeTest = false;
	bool bSmokeTestAimed = false;
	bool bSmokeCorpus = false;
	double SmokeTestTimer = 0.0;

	/** The pawn whose camera was moved over the shoulder; a new pawn gets it too */
	TWeakObjectPtr<APawn> CameraSetFor;
};
