#include "SpellProjectile.h"

#include "Components/SphereComponent.h"
#include "DrawDebugHelpers.h"
#include "Dom/JsonObject.h"
#include "GameFramework/ProjectileMovementComponent.h"
#include "SpellInterpreter.h"

namespace
{
	constexpr float ProjectileRadius = 15.f;
}

ASpellProjectile::ASpellProjectile()
{
	PrimaryActorTick.bCanEverTick = true;

	Collision = CreateDefaultSubobject<USphereComponent>(TEXT("Collision"));
	Collision->InitSphereRadius(ProjectileRadius);
	Collision->SetCollisionProfileName(TEXT("BlockAllDynamic"));
	RootComponent = Collision;

	Movement = CreateDefaultSubobject<UProjectileMovementComponent>(TEXT("Movement"));
	Movement->bRotationFollowsVelocity = true;
	Movement->bShouldBounce = false;
	Movement->ProjectileGravityScale = 0.f;
}

void ASpellProjectile::Launch(const TSharedPtr<FJsonObject>& InSpell, AActor* InCaster, const FVector& Velocity, double InMaxRange, double Lifetime, double GravityScale)
{
	Spell = InSpell;
	Caster = InCaster;
	MaxRange = InMaxRange;
	StartLocation = GetActorLocation();
	Color = SpellInterpreter::SpellColor(Spell);

	Collision->IgnoreActorWhenMoving(Caster, true);
	Movement->OnProjectileStop.AddDynamic(this, &ASpellProjectile::HandleStop);
	Movement->ProjectileGravityScale = GravityScale;
	Movement->Velocity = Velocity;
	if (Lifetime > 0.0)
	{
		SetLifeSpan(Lifetime);
	}
}

void ASpellProjectile::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	DrawDebugSphere(GetWorld(), GetActorLocation(), ProjectileRadius, 12, Color, false, -1.f, 0, 2.f);

	if (FVector::Dist(StartLocation, GetActorLocation()) >= MaxRange)
	{
		Destroy();
	}
}

void ASpellProjectile::HandleStop(const FHitResult& Hit)
{
	if (Spell && IsValid(Caster))
	{
		FSpellContext Context;
		Context.World = GetWorld();
		Context.Caster = Caster;
		Context.ThisActor = this;
		Context.ThisLocation = GetActorLocation();
		Context.ThisFacing = GetActorForwardVector();
		Context.Subject = Hit.GetActor();
		SpellInterpreter::RunTriggers(Spell, TEXT("hit"), Context);
	}
	Destroy();
}
