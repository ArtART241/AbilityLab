#include "SpellProjectile.h"

#include "Components/SphereComponent.h"
#include "DrawDebugHelpers.h"
#include "Dom/JsonObject.h"
#include "GameFramework/ProjectileMovementComponent.h"
#include "SpellBody.h"
#include "SpellFx.h"

namespace
{
	constexpr float ProjectileRadius = 15.f;

	// DECISION: the spec only names low, medium and high; values in cm/s^2
	double TurnRateToAcceleration(const FString& TurnRate)
	{
		return TurnRate == TEXT("high") ? 15000.0 : TurnRate == TEXT("medium") ? 6000.0 : 2500.0;
	}

	double ProjectileNumber(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field, double Default)
	{
		double Value = Default;
		Object->TryGetNumberField(Field, Value);
		return Value;
	}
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

void ASpellProjectile::Launch(const TSharedPtr<FJsonObject>& InSpell, const TSharedPtr<FJsonObject>& Body, AActor* InCaster, const FVector& Velocity, const FSpellContext& Parent)
{
	Spell = InSpell;
	Caster = InCaster;
	StartLocation = GetActorLocation();
	PreviousLocation = StartLocation;
	Color = SpellInterpreter::SpellColor(Spell);
	Speed = Velocity.Size();
	LastVelocity = Velocity;
	MaxRange = ProjectileNumber(Body, TEXT("max_range"), 100.0) * 100.0;

	const double Lifetime = ProjectileNumber(Body, TEXT("lifetime"), 0.0);
	bHasLifetime = Lifetime > 0.0;

	Collision->IgnoreActorWhenMoving(Caster, true);
	Movement->OnProjectileStop.AddDynamic(this, &ASpellProjectile::HandleStop);
	Movement->OnProjectileBounce.AddDynamic(this, &ASpellProjectile::HandleBounce);
	Movement->ProjectileGravityScale = ProjectileNumber(Body, TEXT("gravity"), 0.0);
	Movement->MaxSpeed = Speed;
	Movement->Velocity = Velocity;

	// v0.3: what v0.2 called modifiers sits on the body itself
	BouncesLeft = static_cast<int32>(ProjectileNumber(Body, TEXT("bounce"), 0.0));
	PiercesLeft = static_cast<int32>(ProjectileNumber(Body, TEXT("pierce"), 0.0));
	Body->TryGetBoolField(TEXT("stick_on_impact"), bStickOnImpact);

	// when it stops is part of the event: on_stop {when: [impact, max_range], do?}
	const TSharedPtr<FJsonObject>* OnStop = nullptr;
	const TArray<TSharedPtr<FJsonValue>>* When = nullptr;
	if (Body->TryGetObjectField(TEXT("on_stop"), OnStop) && (*OnStop)->TryGetArrayField(TEXT("when"), When))
	{
		for (const TSharedPtr<FJsonValue>& Value : *When)
		{
			bStopOnImpact |= Value->AsString() == TEXT("impact");
			bStopOnMaxRange |= Value->AsString() == TEXT("max_range");
		}
	}

	FString AimAssist;
	if (Body->TryGetStringField(TEXT("aim_assist"), AimAssist))
	{
		ApplyAimAssist(AimAssist);
	}
	Movement->bShouldBounce = BouncesLeft > 0;
	Movement->Bounciness = 0.9f;
	Movement->Friction = 0.f;

	SpellInterpreter::AddLight(this, Spell);
	Look = SpellInterpreter::LookOf(Spell);
	HitRadius = ProjectileNumber(Body, TEXT("radius"), 0.0) * 100.0;
	SpellFx::AttachTravel(this, Spell, FMath::Max<double>(ProjectileRadius, HitRadius));

	Triggers = NewObject<USpellTriggerComponent>(this);
	Triggers->Setup(Spell, Caster, nullptr, 0.0, Lifetime);
	Triggers->RegisterComponent();

	const TSharedPtr<FJsonObject>* Motion = nullptr;
	if (Body->TryGetObjectField(TEXT("motion"), Motion))
	{
		SetMotion(*Motion, Parent);
	}
	Triggers->Fire(TEXT("start"));
}

void ASpellProjectile::ApplyAimAssist(const FString& Strength)
{
	// DECISION: aim assist homes in on the creature nearest the aim point: within 1 m (weak) or 3 m (strong)
	const double Radius = Strength == TEXT("strong") ? 300.0 : 100.0;
	AActor* Best = nullptr;
	double BestDistance = TNumericLimits<double>::Max();
	const FVector Aim = SpellInterpreter::AimPoint(Caster);
	for (AActor* Entity : SpellInterpreter::EntitiesNear(GetWorld(), Aim, Radius))
	{
		const double Distance = FVector::DistSquared(Entity->GetActorLocation(), Aim);
		if (Entity != Caster && Entity->ActorHasTag(TEXT("Creature")) && Distance < BestDistance)
		{
			Best = Entity;
			BestDistance = Distance;
		}
	}
	if (Best)
	{
		HomeIn(Best, TurnRateToAcceleration(TEXT("high")));
	}
}

void ASpellProjectile::HomeIn(AActor* Target, double Acceleration)
{
	Movement->HomingTargetComponent = Target->GetRootComponent();
	Movement->HomingAccelerationMagnitude = Acceleration;
	Movement->bIsHomingProjectile = true;
}

void ASpellProjectile::Resume(const FVector& Velocity)
{
	bAtRest = false;
	MotionKind = EMotion::Flying;
	Movement->bSimulationEnabled = true;
	Movement->SetUpdatedComponent(Collision);
	Movement->Velocity = Velocity;
}

void ASpellProjectile::SetMotion(const TSharedPtr<FJsonObject>& Motion, const FSpellContext& Context)
{
	FString Kind;
	Motion->TryGetStringField(TEXT("kind"), Kind);

	if (Kind == TEXT("straight"))
	{
		Movement->bIsHomingProjectile = false;
		Resume(GetActorForwardVector() * Speed);
		return;
	}
	if (Kind == TEXT("seek"))
	{
		// v0.3: seek {range, turn_rate, filter?} homes in on the nearest thing in range that passes the filter
		const TSharedPtr<FJsonObject>* Filter = nullptr;
		Motion->TryGetObjectField(TEXT("filter"), Filter);
		FSpellContext Here = Context;
		Here.ThisActor = this;
		AActor* Target = SpellInterpreter::NearestEntity(Here, GetActorLocation(), ProjectileNumber(Motion, TEXT("range"), 1.0), Filter ? *Filter : nullptr);
		if (!Target)
		{
			SpellInterpreter::Report(TEXT("seek: nothing in range"), FColor::Silver);
			return;
		}
		FString TurnRate;
		Motion->TryGetStringField(TEXT("turn_rate"), TurnRate);
		Resume((Target->GetActorLocation() - GetActorLocation()).GetSafeNormal() * Speed);
		HomeIn(Target, TurnRateToAcceleration(TurnRate));
		return;
	}
	if (Kind == TEXT("return"))
	{
		MotionKind = EMotion::Return;
		ReturnAfter = ProjectileNumber(Motion, TEXT("after_distance"), 1.0) * 100.0;
		return;
	}

	// the remaining motions place the body themselves each frame
	Movement->bSimulationEnabled = false;
	Movement->bIsHomingProjectile = false;

	if (Kind == TEXT("stationary"))
	{
		MotionKind = EMotion::Stationary;
		return;
	}

	FString Anchor;
	Motion->TryGetStringField(TEXT("anchor"), Anchor);
	AnchorActor = Anchor == TEXT("caster") ? Caster.Get() : Anchor == TEXT("subject") ? Context.Subject : nullptr;
	AnchorPoint = Anchor == TEXT("aim_point") ? SpellInterpreter::AimPoint(Caster) : GetActorLocation();

	if (Kind == TEXT("orbit"))
	{
		MotionKind = EMotion::Orbit;
		const FVector FromAnchor = GetActorLocation() - AnchorLocation();
		OrbitRadius = FVector2D(FromAnchor.X, FromAnchor.Y).Size();
		OrbitAngle = FMath::Atan2(FromAnchor.Y, FromAnchor.X);
		OrbitSpeed = ProjectileNumber(Motion, TEXT("angular_speed"), 1.0);
	}
	else if (Kind == TEXT("follow"))
	{
		MotionKind = EMotion::Follow;
		const TSharedPtr<FJsonObject>* Offset = nullptr;
		FollowOffset = Motion->TryGetObjectField(TEXT("offset"), Offset)
			? FVector(ProjectileNumber(*Offset, TEXT("forward"), 0.0) * 100.0, 0.0, ProjectileNumber(*Offset, TEXT("up"), 0.0) * 100.0)
			: FVector::ZeroVector;
	}
}

void ASpellProjectile::IgnoreSibling(AActor* Sibling)
{
	Collision->IgnoreActorWhenMoving(Sibling, true);
}

FVector ASpellProjectile::AnchorLocation() const
{
	return IsValid(AnchorActor) ? AnchorActor->GetActorLocation() : AnchorPoint;
}

void ASpellProjectile::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	if (SpellFx::DebugDraw())
	{
		SpellInterpreter::DrawLook(GetWorld(), Look, GetActorLocation(), GetActorForwardVector(), FMath::Max<double>(ProjectileRadius, HitRadius), Color);
	}
	if (HitRadius > 0.0 && !bAtRest && !HitWithinRadius())
	{
		return;
	}

	if (bAtRest)
	{
		return;
	}

	// v0.3.1: max_range counts the path flown, in every motion, so an orbit or a bounce ends too
	Travelled += FVector::Dist(PreviousLocation, GetActorLocation());
	PreviousLocation = GetActorLocation();
	if (Travelled >= MaxRange)
	{
		ReachedMaxRange();
		return;
	}

	if (Movement->bSimulationEnabled && !Movement->Velocity.IsNearlyZero())
	{
		LastVelocity = Movement->Velocity;
	}

	switch (MotionKind)
	{
	case EMotion::Orbit:
	{
		OrbitAngle += OrbitSpeed * DeltaSeconds;
		const FVector Center = AnchorLocation();
		SetActorLocation(FVector(Center.X + OrbitRadius * FMath::Cos(OrbitAngle), Center.Y + OrbitRadius * FMath::Sin(OrbitAngle), Center.Z));
		return;
	}
	case EMotion::Follow:
	{
		const FVector Forward = IsValid(AnchorActor) ? AnchorActor->GetActorForwardVector() : FVector::ForwardVector;
		SetActorLocation(AnchorLocation() + Forward * FollowOffset.X + FVector::UpVector * FollowOffset.Z);
		return;
	}
	case EMotion::Stationary:
		return;
	case EMotion::Return:
		if (!bReturning && FVector::Dist(StartLocation, GetActorLocation()) >= ReturnAfter)
		{
			bReturning = true;
		}
		if (bReturning && IsValid(Caster))
		{
			const FVector ToCaster = Caster->GetActorLocation() - GetActorLocation();
			if (ToCaster.Size() < 100.0)
			{
				Destroy();
				return;
			}
			Movement->Velocity = ToCaster.GetSafeNormal() * Speed;
			return;
		}
		break;
	default:
		break;
	}
}

bool ASpellProjectile::HitWithinRadius()
{
	// DECISION: the collision sphere stays small, so a wide projectile doesn't catch on the ground;
	// what passes within the radius is hit once each, and counts against pierce like a collision
	if (!Triggers)
	{
		return true;
	}
	for (AActor* Entity : SpellInterpreter::EntitiesNear(GetWorld(), GetActorLocation(), HitRadius))
	{
		if (Entity == Caster || Touched.Contains(Entity))
		{
			continue;
		}
		Touched.Add(Entity);
		Collision->IgnoreActorWhenMoving(Entity, true);
		SpellFx::Impact(GetWorld(), Entity->GetActorLocation(), Spell);
		Triggers->Fire(TEXT("hit"), Entity);
		if (IsActorBeingDestroyed())
		{
			return false;
		}
		if (PiercesLeft > 0)
		{
			--PiercesLeft;
		}
		else
		{
			Destroy();
			return false;
		}
	}
	return true;
}

void ASpellProjectile::ReachedMaxRange()
{
	if (bStopOnMaxRange)
	{
		Triggers->Fire(TEXT("stop"));
		if (bHasLifetime)
		{
			// DECISION: a stopped projectile with a lifetime stays where it is until it expires (Lumos Maxima)
			bAtRest = true;
			Movement->bSimulationEnabled = false;
			return;
		}
	}
	else
	{
		// v0.3: on_expire fires "when its time or range runs out"
		Triggers->Fire(TEXT("expire"));
	}
	Destroy();
}

void ASpellProjectile::HandleBounce(const FHitResult& Hit, const FVector& ImpactVelocity)
{
	Triggers->Fire(TEXT("hit"), Hit.GetActor());
	if (--BouncesLeft <= 0)
	{
		Movement->bShouldBounce = false;
	}
}

void ASpellProjectile::HandleStop(const FHitResult& Hit)
{
	if (!Triggers || !IsValid(Caster))
	{
		Destroy();
		return;
	}

	AActor* Subject = Hit.GetActor();
	SpellFx::Impact(GetWorld(), Hit.ImpactPoint, Spell);
	Triggers->Fire(TEXT("hit"), Subject);
	if (IsActorBeingDestroyed())
	{
		return;
	}

	if (PiercesLeft > 0 && Subject)
	{
		--PiercesLeft;
		Collision->IgnoreActorWhenMoving(Subject, true);
		Resume(LastVelocity);
		return;
	}

	if (bStopOnImpact)
	{
		Triggers->Fire(TEXT("stop"));
	}
	if (bStickOnImpact)
	{
		if (UPrimitiveComponent* Surface = Hit.GetComponent())
		{
			AttachToComponent(Surface, FAttachmentTransformRules::KeepWorldTransform);
		}
		bAtRest = true;
		return;
	}
	if (bStopOnImpact && bHasLifetime)
	{
		bAtRest = true;
		return;
	}
	Destroy();
}
