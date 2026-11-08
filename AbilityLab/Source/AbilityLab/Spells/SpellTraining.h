#pragma once

#include "CoreMinimal.h"
#include "CombatDamageable.h"
#include "GameFramework/Actor.h"
#include "Subsystems/WorldSubsystem.h"
#include "SpellTraining.generated.h"

class UMaterialInterface;
class UStaticMesh;
class UStaticMeshComponent;

/** What a training target is; decides its mesh, color, tags and health. */
UENUM()
enum class ESpellTargetKind : uint8
{
	Dummy,
	Shooter,
	Ally,
	MovableBox,
	DestructibleCrate,
	FlammableCrate,
	ConductivePillar,
};

/**
 *  A target in the training ground: a colored block with tags, health and, for shooters, an attack.
 *  It takes damage and healing like the template's combat actors (ICombatDamageable), and vanishes
 *  when its health runs out. Targets without health can't be destroyed by damage.
 */
UCLASS(NotBlueprintable)
class ASpellTrainingTarget : public AActor, public ICombatDamageable
{
	GENERATED_BODY()

	UPROPERTY(VisibleAnywhere, Category = "Components")
	TObjectPtr<UStaticMeshComponent> Mesh;

public:

	ASpellTrainingTarget();

	void Setup(ESpellTargetKind InKind);

	virtual void Tick(float DeltaSeconds) override;

	// ~ICombatDamageable
	virtual void ApplyDamage(float Damage, AActor* DamageCauser, const FVector& DamageLocation, const FVector& DamageImpulse) override;
	virtual void HandleDeath() override;
	virtual void ApplyHealing(float Healing, AActor* Healer) override;
	virtual void NotifyDanger(const FVector& DangerLocation, AActor* DangerSource) override;

	ESpellTargetKind GetKind() const { return Kind; }

private:

	void Shoot();

	UPROPERTY()
	TObjectPtr<UStaticMesh> CubeMesh;

	UPROPERTY()
	TObjectPtr<UStaticMesh> CylinderMesh;

	UPROPERTY()
	TObjectPtr<UMaterialInterface> FlatMaterial;

	ESpellTargetKind Kind = ESpellTargetKind::Dummy;
	FString Label;
	FColor Color = FColor::White;
	float Health = 0.f;
	/** 0 = can't be destroyed by damage */
	float MaxHealth = 0.f;
	double ShotTimer = 0.0;
};

/**
 *  The training ground (Iteration 4): a platform above the level with targets that come back.
 *  T takes the player there and back, R resets it: every target returns to where it started,
 *  and leftover spell bodies, attack shots and the player's states disappear.
 *
 *  DECISION: built from code, like the altar, so the level file stays untouched; and 40 m above
 *  the PlayerStart, so nothing in the level stands in the way. Not built in the other headless
 *  tests, so their targets stay the same. -SpellTrainingTest checks it headless.
 */
UCLASS()
class USpellTrainingSubsystem : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:

	virtual void OnWorldBeginPlay(UWorld& InWorld) override;
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;

	/** Puts every target back and clears what spells left behind. */
	void Reset();

protected:

	virtual bool DoesSupportWorldType(const EWorldType::Type WorldType) const override;

private:

	void BuildPlatform(UWorld& World);
	void SpawnTargets();
	void TogglePlayer(APawn* Player);
	void TickTest(float DeltaTime, APawn* Player);
	int32 CountLiving(ESpellTargetKind Kind) const;

	bool bBuilt = false;
	FVector Origin = FVector::ZeroVector;
	FVector Forward = FVector::ForwardVector;
	FVector Right = FVector::RightVector;
	double SurfaceZ = 0.0;

	/** Where the player was before going up, to go back there */
	FVector ReturnLocation = FVector::ZeroVector;
	bool bPlayerInArena = false;

	TArray<TWeakObjectPtr<ASpellTrainingTarget>> Targets;
	int32 LayoutCount = 0;

	bool bTest = false;
	double TestTime = 0.0;
	int32 TestStep = 0;
	int32 TestFailures = 0;
	float TestHealth = 0.f;
	int32 TestBlocked = 0;
};
