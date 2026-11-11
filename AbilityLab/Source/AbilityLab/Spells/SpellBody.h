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
 *  Runs the events of a body that exists over time: on_start, on_after, on_every, on_enter,
 *  on_near, on_expire, on_recast (v0.3: one of each per body, as fields of the body).
 *  Shared by projectiles and ASpellBody.
 */
UCLASS()
class USpellTriggerComponent : public UActorComponent
{
	GENERATED_BODY()

public:

	USpellTriggerComponent();

	/** InShape is set for zones, so they know their occupants. InLifetime in seconds, 0 = no limit. */
	void Setup(const TSharedPtr<FJsonObject>& InSpell, AActor* InCaster, const TSharedPtr<FJsonObject>& InShape, double InFalloffRadius, double InLifetime);

	/** Runs the body's `on_<Event>`, if it has one. */
	void Fire(const FString& Event, AActor* Subject = nullptr);

	/** Finds a live body of this spell with `on_recast`, fires it and ends the body. */
	static bool TryRecast(const FString& SpellName, const AActor* InCaster);

	/** How many of this caster's spell bodies are alive: projectiles, orbs, zones and barriers. */
	static int32 LiveBodiesOf(const AActor* InCaster);

	virtual void TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction) override;
	virtual void EndPlay(const EEndPlayReason::Type EndPlayReason) override;

private:

	FSpellContext MakeContext(AActor* Subject) const;
	bool IsOwnerGone() const;

	/** The body's event object, e.g. on_every's {interval, do}; nullptr if it has none or it's a list. */
	TSharedPtr<FJsonObject> EventObject(const FString& Event) const;

	TSharedPtr<FJsonObject> Spell;
	TSharedPtr<FJsonObject> Shape;

	UPROPERTY()
	TObjectPtr<AActor> Caster;

	double FalloffRadius = 0.0;
	double Lifetime = 0.0;
	double Elapsed = 0.0;

	/** When on_after and on_every fire next, in seconds since the start; negative = never */
	double NextAfter = -1.0;
	double NextEvery = -1.0;

	/** on_near fires once per body */
	bool bNearPending = false;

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

	const TSharedPtr<FJsonObject>& GetSpell() const { return Spell; }

private:

	void SetupBarrier();

	TSharedPtr<FJsonObject> Spell;
	TSharedPtr<FJsonObject> Body;
	TSharedPtr<FJsonObject> Shape;

	UPROPERTY()
	TObjectPtr<AActor> Caster;

	FColor Color = FColor::White;
	FString Look;
	bool bFollowsAnchor = false;
};
