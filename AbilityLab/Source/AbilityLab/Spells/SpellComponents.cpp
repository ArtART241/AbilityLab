#include "SpellComponents.h"

#include "CombatDamageable.h"
#include "Components/PrimitiveComponent.h"
#include "DrawDebugHelpers.h"
#include "GameFramework/Actor.h"
#include "GameFramework/Character.h"
#include "GameFramework/CharacterMovementComponent.h"
#include "NiagaraComponent.h"
#include "SpellFx.h"
#include "SpellInterpreter.h"

namespace
{
	const FName Burning(TEXT("burning"));
	const FName Frozen(TEXT("frozen"));
	const FName Wet(TEXT("wet"));
	const FName Petrified(TEXT("petrified"));
	const FName Slowed(TEXT("slowed"));
	const FName Levitating(TEXT("levitating"));
	const FName Asleep(TEXT("asleep"));
	const FName Rooted(TEXT("rooted"));
	const FName Invisible(TEXT("invisible"));
	const FName Poisoned(TEXT("poisoned"));

	// DECISION: the spec leaves these numbers to the engine (§5.2, §5.3); they are first guesses.
	constexpr double BurnDamagePerSecond = 2.0;
	constexpr double PoisonDamagePerSecond = 2.0;
	constexpr double ReactionDuration = 5.0;
	constexpr double SlowedSpeedFactor = 0.5;
	constexpr double LevitateLiftSpeed = 150.0;
	constexpr double LevitateDamping = 2.0;

	void ForEachSimulatingPrimitive(AActor* Actor, TFunctionRef<void(UPrimitiveComponent*)> Visit)
	{
		TArray<UPrimitiveComponent*> Primitives;
		Actor->GetComponents(Primitives);
		for (UPrimitiveComponent* Primitive : Primitives)
		{
			if (Primitive->IsSimulatingPhysics())
			{
				Visit(Primitive);
			}
		}
	}

	UCharacterMovementComponent* MovementOf(AActor* Actor)
	{
		const ACharacter* Character = Cast<ACharacter>(Actor);
		return Character ? Character->GetCharacterMovement() : nullptr;
	}
}

// --- states -------------------------------------------------------------------------

USpellStateComponent::USpellStateComponent()
{
	PrimaryComponentTick.bCanEverTick = true;
}

void USpellStateComponent::ApplyState(AActor* Target, FName State, double Duration)
{
	// spec §5.3: burning on wet only makes steam
	if (State == Burning && HasState(Target, Wet))
	{
		RemoveState(Target, Wet);
		SpellInterpreter::Report(FString::Printf(TEXT("steam: %s dries instead of burning"), *Target->GetActorNameOrLabel()), FColor::Silver);
		return;
	}

	USpellStateComponent* States = Target->FindComponentByClass<USpellStateComponent>();
	if (!States)
	{
		States = NewObject<USpellStateComponent>(Target);
		States->RegisterComponent();
	}
	const bool bIsNew = !States->Remaining.Contains(State);
	States->Remaining.Add(State, Duration);
	if (bIsNew)
	{
		States->Enter(State);
	}
	SpellInterpreter::Report(FString::Printf(TEXT("%s %.1f s -> %s"), *State.ToString(), Duration, *Target->GetActorNameOrLabel()), FColor::Emerald);
}

void USpellStateComponent::ClearStates(AActor* Target)
{
	if (USpellStateComponent* States = Target ? Target->FindComponentByClass<USpellStateComponent>() : nullptr)
	{
		TArray<FName> Active;
		States->Remaining.GetKeys(Active);
		for (const FName& State : Active)
		{
			RemoveState(Target, State);
		}
	}
}

void USpellStateComponent::RemoveState(AActor* Target, FName State)
{
	USpellStateComponent* States = Target->FindComponentByClass<USpellStateComponent>();
	if (States && States->Remaining.Remove(State) > 0)
	{
		States->Exit(State);
		SpellInterpreter::Report(FString::Printf(TEXT("%s ends -> %s"), *State.ToString(), *Target->GetActorNameOrLabel()), FColor::Emerald);
	}
}

bool USpellStateComponent::HasState(const AActor* Target, FName State)
{
	const USpellStateComponent* States = Target->FindComponentByClass<USpellStateComponent>();
	return States && States->Remaining.Contains(State);
}

void USpellStateComponent::ReactToElement(AActor* Target, const FString& Element)
{
	if (Element == TEXT("fire"))
	{
		if (HasState(Target, Wet))
		{
			RemoveState(Target, Wet);
			SpellInterpreter::Report(FString::Printf(TEXT("steam: %s dries"), *Target->GetActorNameOrLabel()), FColor::Silver);
		}
		else if (HasState(Target, Frozen))
		{
			RemoveState(Target, Frozen);
			ApplyState(Target, Wet, ReactionDuration);
		}
		else if (Target->ActorHasTag(TEXT("Flammable")))
		{
			ApplyState(Target, Burning, ReactionDuration);
		}
	}
	else if (Element == TEXT("ice") && HasState(Target, Wet))
	{
		RemoveState(Target, Wet);
		ApplyState(Target, Frozen, ReactionDuration);
	}
}

void USpellStateComponent::TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction)
{
	Super::TickComponent(DeltaTime, TickType, ThisTickFunction);

	AActor* Owner = GetOwner();
	TArray<FName> Expired;
	FString Label;
	for (TPair<FName, double>& Entry : Remaining)
	{
		Entry.Value -= DeltaTime;
		if (Entry.Value <= 0.0)
		{
			Expired.Add(Entry.Key);
		}
		else
		{
			Label += FString::Printf(TEXT("%s %.0fs  "), *Entry.Key.ToString(), Entry.Value);
		}
	}
	for (const FName& State : Expired)
	{
		RemoveState(Owner, State);
	}
	if (!Label.IsEmpty())
	{
		DrawDebugString(GetWorld(), Owner->GetActorLocation() + FVector::UpVector * 130.0, Label, nullptr, FColor::Emerald, 0.f);
	}

	// damage over time: burning, and since v0.3 poisoned, which works the same way
	const auto Hurt = [Owner](double& Timer, double DeltaTime, double PerSecond, const TCHAR* Word)
	{
		Timer += DeltaTime;
		if (Timer >= 1.0)
		{
			Timer -= 1.0;
			USpellHealthComponent::Damage(Owner, PerSecond, Owner, Owner->GetActorLocation());
			SpellInterpreter::Report(FString::Printf(TEXT("%s %.0f -> %s"), Word, PerSecond, *Owner->GetActorNameOrLabel()), FColor::Red);
		}
	};
	if (Remaining.Contains(Burning))
	{
		Hurt(BurnTimer, DeltaTime, BurnDamagePerSecond, TEXT("burn"));
	}
	if (Remaining.Contains(Poisoned))
	{
		Hurt(PoisonTimer, DeltaTime, PoisonDamagePerSecond, TEXT("poison"));
	}
}

void USpellStateComponent::Enter(FName State)
{
	AActor* Owner = GetOwner();
	UCharacterMovementComponent* Movement = MovementOf(Owner);
	if (UNiagaraComponent* Effect = SpellFx::AttachState(Owner, State))
	{
		Effects.Add(State, Effect);
	}

	if (IsHeld())
	{
		Hold();
	}
	else if (State == Slowed && Movement)
	{
		Movement->MaxWalkSpeed *= SlowedSpeedFactor;
	}
	else if (State == Invisible)
	{
		// DECISION: hidden from view only; nothing in the level looks for the player yet
		Owner->SetActorHiddenInGame(true);
	}
	else if (State == Levitating)
	{
		if (Movement)
		{
			Movement->SetMovementMode(MOVE_Flying);
			Movement->Velocity = FVector::UpVector * LevitateLiftSpeed;
		}
		ForEachSimulatingPrimitive(Owner, [](UPrimitiveComponent* Primitive)
		{
			Primitive->SetEnableGravity(false);
			Primitive->SetLinearDamping(LevitateDamping);
			Primitive->AddImpulse(FVector::UpVector * LevitateLiftSpeed, NAME_None, true);
		});
	}
}

void USpellStateComponent::Exit(FName State)
{
	AActor* Owner = GetOwner();
	UCharacterMovementComponent* Movement = MovementOf(Owner);
	TWeakObjectPtr<UNiagaraComponent> Effect;
	if (Effects.RemoveAndCopyValue(State, Effect) && Effect.IsValid())
	{
		Effect->DestroyComponent();
	}

	if (!IsHeld())
	{
		Release();
	}
	if (State == Slowed && Movement)
	{
		Movement->MaxWalkSpeed /= SlowedSpeedFactor;
	}
	else if (State == Invisible)
	{
		Owner->SetActorHiddenInGame(false);
	}
	else if (State == Levitating)
	{
		if (Movement)
		{
			Movement->SetMovementMode(MOVE_Falling);
		}
		ForEachSimulatingPrimitive(Owner, [](UPrimitiveComponent* Primitive)
		{
			Primitive->SetEnableGravity(true);
			Primitive->SetLinearDamping(0.01f);
		});
	}
}

bool USpellStateComponent::IsHeld() const
{
	// DECISION: frozen, petrified, asleep and rooted all just stop the actor for now. The spec's
	// petrified (animation off, physics on, topples) needs real creatures to try it on; rooted
	// (v0.3) is the one that is meant to only stop it.
	return Remaining.Contains(Frozen) || Remaining.Contains(Petrified) || Remaining.Contains(Asleep) || Remaining.Contains(Rooted);
}

void USpellStateComponent::Hold()
{
	if (bHeld)
	{
		return;
	}
	bHeld = true;
	AActor* Owner = GetOwner();
	if (UCharacterMovementComponent* Movement = MovementOf(Owner))
	{
		Movement->DisableMovement();
	}
	ForEachSimulatingPrimitive(Owner, [this](UPrimitiveComponent* Primitive)
	{
		Primitive->SetSimulatePhysics(false);
		HeldPrimitives.Add(Primitive);
	});
}

void USpellStateComponent::Release()
{
	if (!bHeld)
	{
		return;
	}
	bHeld = false;
	if (UCharacterMovementComponent* Movement = MovementOf(GetOwner()))
	{
		Movement->SetMovementMode(MOVE_Walking);
	}
	for (const TWeakObjectPtr<UPrimitiveComponent>& Primitive : HeldPrimitives)
	{
		if (Primitive.IsValid())
		{
			Primitive->SetSimulatePhysics(true);
		}
	}
	HeldPrimitives.Reset();
}

// --- carry --------------------------------------------------------------------------

USpellCarryComponent::USpellCarryComponent()
{
	PrimaryComponentTick.bCanEverTick = true;
}

void USpellCarryComponent::StartCarry(AActor* Target, AActor* InFollowActor, const FVector& InDestination, double InSpeed, double InLift, double InStopDistance)
{
	if (USpellCarryComponent* Existing = Target->FindComponentByClass<USpellCarryComponent>())
	{
		Existing->Finish();
	}

	USpellCarryComponent* Carry = NewObject<USpellCarryComponent>(Target);
	Carry->FollowActor = InFollowActor;
	Carry->Destination = InDestination;
	Carry->Speed = InSpeed;
	Carry->Lift = InLift;
	Carry->StopDistance = InStopDistance;
	const FVector Goal = InFollowActor ? InFollowActor->GetActorLocation() : InDestination;
	Carry->StartDistance = FVector::Dist(Target->GetActorLocation(), Goal);

	// physics would fight the move, and it can only be switched off on the part that moves the actor
	UPrimitiveComponent* Root = Cast<UPrimitiveComponent>(Target->GetRootComponent());
	if (Root && Root->IsSimulatingPhysics())
	{
		Root->SetSimulatePhysics(false);
		Carry->SuspendedPhysics = Root;
	}
	Carry->RegisterComponent();
}

void USpellCarryComponent::TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction)
{
	Super::TickComponent(DeltaTime, TickType, ThisTickFunction);

	AActor* Owner = GetOwner();
	const FVector Goal = IsValid(FollowActor) ? FollowActor->GetActorLocation() : Destination;
	const FVector Current = Owner->GetActorLocation() - FVector::UpVector * CurrentLift;
	const double Distance = FVector::Dist(Current, Goal);
	if (Distance <= StopDistance)
	{
		Finish();
		return;
	}

	const FVector Next = Current + (Goal - Current).GetSafeNormal() * FMath::Min(Speed * DeltaTime, Distance - StopDistance);
	const double Progress = StartDistance > 0.0 ? FMath::Clamp(1.0 - FVector::Dist(Next, Goal) / StartDistance, 0.0, 1.0) : 1.0;
	CurrentLift = Lift * FMath::Sin(Progress * UE_DOUBLE_PI);
	Owner->SetActorLocation(Next + FVector::UpVector * CurrentLift, false, nullptr, ETeleportType::TeleportPhysics);
}

void USpellCarryComponent::Finish()
{
	if (SuspendedPhysics)
	{
		SuspendedPhysics->SetSimulatePhysics(true);
	}
	DestroyComponent();
}

// --- health ---------------------------------------------------------------------------

USpellHealthComponent* USpellHealthComponent::Of(const AActor* Actor)
{
	return Actor ? Actor->FindComponentByClass<USpellHealthComponent>() : nullptr;
}

USpellHealthComponent* USpellHealthComponent::AddTo(AActor* Actor)
{
	if (USpellHealthComponent* Existing = Of(Actor))
	{
		return Existing;
	}
	USpellHealthComponent* Health = NewObject<USpellHealthComponent>(Actor);
	Health->RegisterComponent();
	return Health;
}

bool USpellHealthComponent::CanBeHurt(const AActor* Target)
{
	return Target && (Target->GetClass()->ImplementsInterface(UCombatDamageable::StaticClass()) || Of(Target));
}

void USpellHealthComponent::Damage(AActor* Target, float Amount, AActor* Causer, const FVector& Location)
{
	if (!Target || Amount <= 0.f)
	{
		return;
	}
	if (ICombatDamageable* Damageable = Cast<ICombatDamageable>(Target))
	{
		Damageable->ApplyDamage(Amount, Causer, Location, FVector::ZeroVector);
	}
	else if (USpellHealthComponent* Health = Of(Target))
	{
		Health->TakeHit(Amount);
	}
}

void USpellHealthComponent::Heal(AActor* Target, float Amount, AActor* Healer)
{
	if (!Target || Amount <= 0.f)
	{
		return;
	}
	if (ICombatDamageable* Damageable = Cast<ICombatDamageable>(Target))
	{
		Damageable->ApplyHealing(Amount, Healer);
	}
	else if (USpellHealthComponent* Health = Of(Target))
	{
		Health->Health = FMath::Min(Health->MaxHealth, Health->Health + Amount);
	}
}

void USpellHealthComponent::TakeHit(float Amount)
{
	Health = FMath::Max(0.f, Health - Amount);
	LastHitTime = GetWorld() ? GetWorld()->GetTimeSeconds() : 0.0;
	if (Health <= 0.f)
	{
		SpellInterpreter::Report(TEXT("you went down; health refills (the training ground has no death)"), FColor::Red);
		Health = MaxHealth;
	}
}

float USpellHealthComponent::HitFlash() const
{
	const double Since = GetWorld() ? GetWorld()->GetTimeSeconds() - LastHitTime : 100.0;
	return static_cast<float>(FMath::Clamp(1.0 - Since / 0.5, 0.0, 1.0));
}
