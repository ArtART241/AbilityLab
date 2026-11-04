#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "SpellProjectile.generated.h"

class FJsonObject;
class UProjectileMovementComponent;
class USphereComponent;

/**
 *  The `projectile` body of a spell: flies, and fires the spell's `hit` trigger
 *  when it hits something. Drawn with debug shapes for now.
 */
UCLASS(NotBlueprintable)
class ASpellProjectile : public AActor
{
	GENERATED_BODY()

	UPROPERTY(VisibleAnywhere, Category = "Components")
	TObjectPtr<USphereComponent> Collision;

	UPROPERTY(VisibleAnywhere, Category = "Components")
	TObjectPtr<UProjectileMovementComponent> Movement;

public:

	ASpellProjectile();

	/** Starts the flight. Lifetime in seconds (0 = none), MaxRange in cm, GravityScale as in the DSL's `gravity`. */
	void Launch(const TSharedPtr<FJsonObject>& InSpell, AActor* InCaster, const FVector& Velocity, double InMaxRange, double Lifetime, double GravityScale);

	virtual void Tick(float DeltaSeconds) override;

protected:

	UFUNCTION()
	void HandleStop(const FHitResult& Hit);

private:

	/** The program this body belongs to; its triggers run on hit. */
	TSharedPtr<FJsonObject> Spell;

	UPROPERTY()
	TObjectPtr<AActor> Caster;

	FVector StartLocation = FVector::ZeroVector;
	double MaxRange = 0.0;
	FColor Color = FColor::White;
};
