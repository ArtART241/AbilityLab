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
 *  Health for an actor that has none of its own: the template's player character.
 *  Added to the player by the lab subsystem. Damage and healing from spells and attacks go
 *  through Damage() and Heal(), which use the actor's own health (ICombatDamageable) first.
 *
 *  DECISION: nobody dies in the training ground. At zero the player is told so and health
 *  refills, so a test session isn't cut short. R refills it as well.
 */
UCLASS()
class USpellHealthComponent : public UActorComponent
{
	GENERATED_BODY()

public:

	static void Damage(AActor* Target, float Amount, AActor* Causer, const FVector& Location);
	static void Heal(AActor* Target, float Amount, AActor* Healer);

	/** Whether Damage() does anything to this actor. */
	static bool CanBeHurt(const AActor* Target);

	static USpellHealthComponent* Of(const AActor* Actor);
	static USpellHealthComponent* AddTo(AActor* Actor);

	float GetHealth() const { return Health; }
	float GetMaxHealth() const { return MaxHealth; }
	void Refill() { Health = MaxHealth; }

	/** 1 right after a hit, fading to 0 within half a second; for the HUD. */
	float HitFlash() const;

private:

	void TakeHit(float Amount);

	float MaxHealth = 100.f;
	float Health = 100.f;
	double LastHitTime = -100.0;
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
