#include "SpellAttacker.h"

#include "CombatDamageable.h"
#include "Components/SceneComponent.h"
#include "Components/SphereComponent.h"
#include "DrawDebugHelpers.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"
#include "GameFramework/PlayerStart.h"
#include "HAL/IConsoleManager.h"
#include "Kismet/GameplayStatics.h"
#include "SpellBody.h"
#include "SpellComponents.h"
#include "SpellFx.h"
#include "SpellInterpreter.h"

namespace
{
	// DECISION: first guesses, slow enough to react to
	constexpr double ShotInterval = 2.5;
	constexpr double ShotSpeed = 1200.0; // cm/s
	constexpr float ShotDamage = 5.f;
	constexpr float ShotRadius = 20.f;
	constexpr float ShotLifeSpan = 6.f;
	constexpr double ShotHeight = 120.0;
	constexpr double BesideDummy = 300.0;

	UWorld* PlayWorld(UWorld* Given)
	{
		if (Given && Given->IsGameWorld())
		{
			return Given;
		}
		for (const FWorldContext& Context : GEngine->GetWorldContexts())
		{
			if (Context.WorldType == EWorldType::PIE || Context.WorldType == EWorldType::Game)
			{
				return Context.World();
			}
		}
		return nullptr;
	}

	void ToggleAttacker(const TArray<FString>& Args, UWorld* GivenWorld)
	{
		UWorld* World = PlayWorld(GivenWorld);
		if (!World)
		{
			SpellInterpreter::Report(TEXT("Spell.Attacker needs a running game (press Play first)"), FColor::Orange);
			return;
		}
		bool bRemoved = false;
		for (TActorIterator<ASpellAttacker> It(World); It; ++It)
		{
			It->Destroy();
			bRemoved = true;
		}
		if (bRemoved)
		{
			SpellInterpreter::Report(TEXT("attacker removed"), FColor::Orange);
		}
		else if (ASpellAttacker::SpawnInto(World))
		{
			SpellInterpreter::Report(TEXT("attacker placed: it shoots at you, tagged Attack"), FColor::Orange);
		}
	}

	FAutoConsoleCommandWithWorldAndArgs GAttackerCommand(
		TEXT("Spell.Attacker"),
		TEXT("Places or removes something that shoots at the player, for spells that react to attacks"),
		FConsoleCommandWithWorldAndArgsDelegate::CreateStatic(&ToggleAttacker));
}

// --- shots ----------------------------------------------------------------------------

int32 ASpellAttackShot::BlockedCount = 0;

ASpellAttackShot::ASpellAttackShot()
{
	PrimaryActorTick.bCanEverTick = true;
	InitialLifeSpan = ShotLifeSpan;
	Tags.Add(TEXT("Attack"));

	Sphere = CreateDefaultSubobject<USphereComponent>(TEXT("Sphere"));
	Sphere->InitSphereRadius(ShotRadius);
	Sphere->SetCollisionProfileName(TEXT("PhysicsActor")); // PhysicsBody: spells find it, impulse moves it
	Sphere->SetNotifyRigidBodyCollision(true);
	RootComponent = Sphere;
}

void ASpellAttackShot::Launch(AActor* InShooter, const FVector& Velocity, float InDamage)
{
	Shooter = InShooter;
	Damage = InDamage;
	Sphere->IgnoreActorWhenMoving(InShooter, true);
	Sphere->SetSimulatePhysics(true);
	Sphere->SetEnableGravity(false);
	Sphere->SetLinearDamping(0.f);
	Sphere->SetPhysicsLinearVelocity(Velocity);
	Sphere->OnComponentHit.AddDynamic(this, &ASpellAttackShot::HandleHit);
	SpellFx::AttachAttack(this);
}

void ASpellAttackShot::HandleHit(UPrimitiveComponent* HitComponent, AActor* Other, UPrimitiveComponent* OtherComponent, FVector NormalImpulse, const FHitResult& Hit)
{
	if (!Other || Other == Shooter || IsActorBeingDestroyed())
	{
		return;
	}
	// only barriers collide with shots among spell bodies
	if (const ASpellBody* Barrier = Cast<ASpellBody>(Other))
	{
		++BlockedCount;
		SpellFx::Impact(GetWorld(), Hit.ImpactPoint, Barrier->GetSpell());
		FString Name = TEXT("a barrier");
		if (Barrier->GetSpell())
		{
			Barrier->GetSpell()->TryGetStringField(TEXT("name"), Name);
		}
		SpellInterpreter::Report(FString::Printf(TEXT("attack blocked by %s"), *Name), FColor::Cyan);
		Destroy();
		return;
	}
	if (USpellHealthComponent::CanBeHurt(Other))
	{
		USpellHealthComponent::Damage(Other, Damage, this, Hit.ImpactPoint);
		SpellInterpreter::Report(FString::Printf(TEXT("attack hits %s for %.0f"), *Other->GetActorNameOrLabel(), Damage), FColor::Red);
	}
	Destroy();
}

void ASpellAttackShot::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	if (SpellFx::DebugDraw())
	{
		DrawDebugSphere(GetWorld(), GetActorLocation(), ShotRadius, 8, FColor::Red, false, -1.f, 0, 2.f);
	}
}

// --- the attacker ---------------------------------------------------------------------

ASpellAttacker::ASpellAttacker()
{
	PrimaryActorTick.bCanEverTick = true;
	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	// an enemy spells can aim at, but nothing that breaks or dies
	Tags.Add(TEXT("Enemy"));
}

ASpellAttacker* ASpellAttacker::SpawnInto(UWorld* World)
{
	FVector Location = FVector::ZeroVector;
	TArray<AActor*> Creatures;
	UGameplayStatics::GetAllActorsWithTag(World, TEXT("Creature"), Creatures);
	const AActor* Dummy = nullptr;
	for (const AActor* Creature : Creatures)
	{
		const APawn* Pawn = Cast<APawn>(Creature);
		if (!Pawn || !Pawn->IsPlayerControlled())
		{
			Dummy = Creature;
			break;
		}
	}
	if (Dummy)
	{
		Location = Dummy->GetActorLocation() + Dummy->GetActorRightVector() * BesideDummy;
	}
	else if (const AActor* Start = UGameplayStatics::GetActorOfClass(World, APlayerStart::StaticClass()))
	{
		Location = Start->GetActorLocation() + Start->GetActorForwardVector() * 1000.0;
	}

	FActorSpawnParameters Params;
	Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	return World->SpawnActor<ASpellAttacker>(Location, FRotator::ZeroRotator, Params);
}

void ASpellAttacker::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	const FVector Muzzle = GetActorLocation() + FVector::UpVector * ShotHeight;
	DrawDebugBox(GetWorld(), Muzzle, FVector(30.0), FColor::Red, false, -1.f, 0, 3.f);

	const APlayerController* Controller = GetWorld()->GetFirstPlayerController();
	const APawn* Player = Controller ? Controller->GetPawn() : nullptr;
	Timer += DeltaSeconds;
	if (!Player || Timer < ShotInterval)
	{
		return;
	}
	Timer = 0.0;

	const FVector Direction = (Player->GetActorLocation() - Muzzle).GetSafeNormal();
	const FVector Start = Muzzle + Direction * 60.0;
	FActorSpawnParameters Params;
	Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	if (ASpellAttackShot* Shot = GetWorld()->SpawnActor<ASpellAttackShot>(Start, Direction.Rotation(), Params))
	{
		Shot->Launch(this, Direction * ShotSpeed, ShotDamage);
	}
}
