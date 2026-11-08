#pragma once

#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "SpellComponents.generated.h"

class UPrimitiveComponent;

/**
 *  The world states of one actor (spec §5.2): what it is under, for how long, and what
 *  that does to it. Added to an actor the first time it receives a state.
 */
UCLASS()
class USpellStateComponent : public UActorComponent
{
	GENERATED_BODY()

public:

	USpellStateComponent();

	static void ApplyState(AActor* Target, FName State, double Duration);
	static void RemoveState(AActor* Target, FName State);
	static bool HasState(const AActor* Target, FName State);

	/** The interaction rules for a hit of this element (spec §5.3). */
	static void ReactToElement(AActor* Target, const FString& Element);

	/** Ends every state on the actor, undoing what each one changed (the training ground's reset). */
	static void ClearStates(AActor* Target);

	virtual void TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction) override;

private:

	void Enter(FName State);
	void Exit(FName State);
	bool IsHeld() const;
	void Hold();
	void Release();

	/** State -> seconds left */
	TMap<FName, double> Remaining;

	/** State -> its looping effect */
	TMap<FName, TWeakObjectPtr<class UNiagaraComponent>> Effects;

	/** Physics parts switched off while the actor is held by a state */
	TArray<TWeakObjectPtr<UPrimitiveComponent>> HeldPrimitives;

	bool bHeld = false;
	double BurnTimer = 0.0;
	double PoisonTimer = 0.0;
};

/**
 *  The `carry` effect: moves its actor to a destination, then hands it back to physics.
 *  Added for the duration of the move.
 */
UCLASS()
class USpellCarryComponent : public UActorComponent
{
	GENERATED_BODY()

public:

	USpellCarryComponent();

	/** Destination is FollowActor's location if set, otherwise Destination. Values in cm and cm/s. */
	static void StartCarry(AActor* Target, AActor* InFollowActor, const FVector& InDestination, double InSpeed, double InLift, double InStopDistance);

	virtual void TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction) override;

private:

	void Finish();

	UPROPERTY()
	TObjectPtr<AActor> FollowActor;

	UPROPERTY()
	TObjectPtr<UPrimitiveComponent> SuspendedPhysics;

	FVector Destination = FVector::ZeroVector;
	double Speed = 0.0;
	double Lift = 0.0;
	double StopDistance = 0.0;
	double StartDistance = 0.0;
	double CurrentLift = 0.0;
};
