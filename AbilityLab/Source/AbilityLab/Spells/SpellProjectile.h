#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "SpellInterpreter.h"
#include "SpellProjectile.generated.h"

class FJsonObject;
class UProjectileMovementComponent;
class USphereComponent;
class USpellTriggerComponent;

/**
 *  The `projectile` body of a spell (spec §4.1, §4.4): flies, moves as its motion says,
 *  and fires the spell's triggers. Drawn with debug shapes for now.
 */
UCLASS(NotBlueprintable)
class ASpellProjectile : public AActor
{
	GENERATED_BODY()

	UPROPERTY(VisibleAnywhere, Category = "Components")
	TObjectPtr<USphereComponent> Collision;

	UPROPERTY(VisibleAnywhere, Category = "Components")
	TObjectPtr<UProjectileMovementComponent> Movement;

	UPROPERTY()
	TObjectPtr<USpellTriggerComponent> Triggers;

public:

	ASpellProjectile();

	/** Starts the flight. Velocity in cm/s; everything else comes from the body's fields. */
	void Launch(const TSharedPtr<FJsonObject>& InSpell, const TSharedPtr<FJsonObject>& Body, AActor* InCaster, const FVector& Velocity, const FSpellContext& Parent);

	/** Changes how it moves: the body's `motion`, or a `set_motion` action. */
	void SetMotion(const TSharedPtr<FJsonObject>& Motion, const FSpellContext& Context);

	/** Projectiles of the same cast don't collide with each other. */
	void IgnoreSibling(AActor* Sibling);

	virtual void Tick(float DeltaSeconds) override;

protected:

	UFUNCTION()
	void HandleStop(const FHitResult& Hit);

	UFUNCTION()
	void HandleBounce(const FHitResult& Hit, const FVector& ImpactVelocity);

private:

	enum class EMotion { Flying, Orbit, Follow, Return, Stationary };

	/** Flies again after the movement component stopped or was paused. */
	void Resume(const FVector& Velocity);
	void HomeIn(AActor* Target, double Acceleration);
	void ReachedMaxRange();
	void ApplyAimAssist(const FString& Strength);
	/** A wide projectile hits what it passes within HitRadius. False if that ended it. */
	bool HitWithinRadius();
	FVector AnchorLocation() const;

	TSharedPtr<FJsonObject> Spell;
	FString Look;

	/** v0.3 `radius`, in cm: how wide it hits. 0 = only what it collides with. */
	double HitRadius = 0.0;

	/** What a wide projectile already hit, so each thing is hit once */
	TSet<TWeakObjectPtr<AActor>> Touched;

	UPROPERTY()
	TObjectPtr<AActor> Caster;

	UPROPERTY()
	TObjectPtr<AActor> AnchorActor;

	FVector AnchorPoint = FVector::ZeroVector;
	FVector FollowOffset = FVector::ZeroVector;
	FVector StartLocation = FVector::ZeroVector;
	/** Where it was last tick, to add up the path flown for max_range */
	FVector PreviousLocation = FVector::ZeroVector;
	FVector LastVelocity = FVector::ZeroVector;
	FColor Color = FColor::White;
	EMotion MotionKind = EMotion::Flying;

	/** max_range in cm, against the path flown so far */
	double MaxRange = 0.0;
	double Travelled = 0.0;
	double Speed = 0.0;
	double ReturnAfter = 0.0;
	double OrbitRadius = 0.0;
	double OrbitAngle = 0.0;
	double OrbitSpeed = 0.0;
	int32 BouncesLeft = 0;
	int32 PiercesLeft = 0;
	bool bStickOnImpact = false;
	bool bStopOnImpact = false;
	bool bStopOnMaxRange = false;
	bool bHasLifetime = false;
	bool bReturning = false;
	bool bAtRest = false;
};
