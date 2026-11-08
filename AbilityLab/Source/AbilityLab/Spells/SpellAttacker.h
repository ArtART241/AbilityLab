#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "SpellAttacker.generated.h"

class USphereComponent;

/**
 *  A shot of the attacker: an enemy's attack on its way, tagged `Attack` (DSL v0.3).
 *  Spells can destroy it, pull it, push it or react when it comes near or enters a zone.
 *
 *  DECISION: a physics sphere without gravity rather than a projectile movement component,
 *  so that `impulse` moves it like any other physics object (the Elden Ring dark orb draws
 *  attacks in). Damages what it hits, then disappears; disappears after 6 s anyway.
 */
UCLASS(NotBlueprintable)
class ASpellAttackShot : public AActor
{
	GENERATED_BODY()

	UPROPERTY(VisibleAnywhere, Category = "Components")
	TObjectPtr<USphereComponent> Sphere;

public:

	ASpellAttackShot();

	/** Flies at Velocity (cm/s); Shooter is never hit. */
	void Launch(AActor* InShooter, const FVector& Velocity, float InDamage);

	virtual void Tick(float DeltaSeconds) override;

	/** Shots stopped by a barrier so far, in this session (the training test reads it). */
	static int32 BlockedCount;

private:

	UFUNCTION()
	void HandleHit(UPrimitiveComponent* HitComponent, AActor* Other, UPrimitiveComponent* OtherComponent, FVector NormalImpulse, const FHitResult& Hit);

	UPROPERTY()
	TObjectPtr<AActor> Shooter;

	float Damage = 0.f;
};

/**
 *  Something that attacks the player, so that spells reacting to attacks can be tried
 *  (Iteration 3, step 8). Stands next to the dummy and shoots at the player every few seconds.
 *
 *  DECISION: not in the level by default, because it would get in the way of every other spell.
 *  Console: `Spell.Attacker` toggles it. Command line: `-SpellAttacker` adds it at the start.
 */
UCLASS(NotBlueprintable)
class ASpellAttacker : public AActor
{
	GENERATED_BODY()

public:

	ASpellAttacker();

	virtual void Tick(float DeltaSeconds) override;

	/** Places one next to the first actor tagged `Creature` (the dummy), or in front of the player start. */
	static ASpellAttacker* SpawnInto(UWorld* World);

private:

	double Timer = 0.0;
};
