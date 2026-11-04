#pragma once

#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "GameFramework/Actor.h"
#include "SpellInterpreter.h"
#include "SpellBody.generated.h"

class FJsonObject;
class FJsonValue;
class UBoxComponent;

/**
 *  Runs the triggers of a body that exists over time: start, after, every, enter,
 *  target_in_range, expire, recast (spec §4.5). Shared by projectiles and ASpellBody.
 */
UCLASS()
class USpellTriggerComponent : public UActorComponent
{
	GENERATED_BODY()

public:

	USpellTriggerComponent();

	/** InShape is set for zones, so they know their occupants. InLifetime in seconds, 0 = no limit. */
	void Setup(const TSharedPtr<FJsonObject>& InSpell, AActor* InCaster, const TSharedPtr<FJsonObject>& InShape, double InFalloffRadius, double InLifetime);

	/** Runs all triggers on this event. */
	void Fire(const FString& Event, AActor* Subject = nullptr);

	/** Finds a live body of this spell with a `recast` trigger, fires it and ends the body. */
	static bool TryRecast(const FString& SpellName, const AActor* InCaster);

	virtual void TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction) override;
	virtual void EndPlay(const EEndPlayReason::Type EndPlayReason) override;

private:

	FSpellContext MakeContext(AActor* Subject) const;
	void FireTrigger(const TSharedPtr<FJsonValue>& Trigger, AActor* Subject);
	bool IsOwnerGone() const;

	TSharedPtr<FJsonObject> Spell;
	TSharedPtr<FJsonObject> Shape;

	UPROPERTY()
	TObjectPtr<AActor> Caster;

	double FalloffRadius = 0.0;
	double Lifetime = 0.0;
	double Elapsed = 0.0;

	/** Per trigger: when it fires next, negative = never again */
	TArray<double> NextFire;

	/** Who is inside the zone, to notice who enters */
	TSet<TWeakObjectPtr<AActor>> Inside;

	/** All live bodies, for recast */
	static TArray<TWeakObjectPtr<USpellTriggerComponent>> LiveComponents;
};

/**
 *  The bodies that stay in the world without flying: orb, zone with a duration, barrier.
 *  Drawn with debug shapes for now.
 */
UCLASS(NotBlueprintable)
class ASpellBody : public AActor
{
	GENERATED_BODY()

	UPROPERTY(VisibleAnywhere, Category = "Components")
	TObjectPtr<USceneComponent> Root;

	UPROPERTY(VisibleAnywhere, Category = "Components")
	TObjectPtr<UBoxComponent> Blocker;

	UPROPERTY()
	TObjectPtr<USpellTriggerComponent> Triggers;

public:

	ASpellBody();

	void Setup(const TSharedPtr<FJsonObject>& InSpell, const TSharedPtr<FJsonObject>& InBody, AActor* InCaster);

	virtual void Tick(float DeltaSeconds) override;

private:

	void SetupBarrier();

	TSharedPtr<FJsonObject> Body;
	TSharedPtr<FJsonObject> Shape;

	UPROPERTY()
	TObjectPtr<AActor> Caster;

	FColor Color = FColor::White;
	bool bFollowsCaster = false;
};
