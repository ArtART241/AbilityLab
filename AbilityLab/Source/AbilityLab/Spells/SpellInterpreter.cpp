#include "SpellInterpreter.h"

#include "AbilityLab.h"
#include "CombatDamageable.h"
#include "DrawDebugHelpers.h"
#include "Dom/JsonObject.h"
#include "Engine/Engine.h"
#include "Engine/OverlapResult.h"
#include "Engine/World.h"
#include "GameFramework/Character.h"
#include "GameFramework/PlayerController.h"
#include "HAL/IConsoleManager.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "GameFramework/CharacterMovementComponent.h"
#include "Components/PointLightComponent.h"
#include "SpellBody.h"
#include "SpellComponents.h"
#include "SpellFx.h"
#include "SpellProjectile.h"
#include "SpellValidator.h"
#include "TimerManager.h"

namespace
{
	/** The DSL uses metres, Unreal centimetres (CAVEATS C-07): convert here and nowhere else. */
	double ToCm(double Metres)
	{
		return Metres * 100.0;
	}

	double NumberOr(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field, double Default)
	{
		double Value = Default;
		Object->TryGetNumberField(Field, Value);
		return Value;
	}

	FString StringOr(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field, const FString& Default)
	{
		FString Value = Default;
		Object->TryGetStringField(Field, Value);
		return Value;
	}

	TSharedPtr<FJsonObject> ObjectOrNull(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field)
	{
		const TSharedPtr<FJsonObject>* Value = nullptr;
		return Object->TryGetObjectField(Field, Value) ? *Value : nullptr;
	}

	bool ListContainsAny(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field, TFunctionRef<bool(const FString&)> Predicate)
	{
		const TArray<TSharedPtr<FJsonValue>>* Values = nullptr;
		if (Object->TryGetArrayField(Field, Values))
		{
			for (const TSharedPtr<FJsonValue>& Value : *Values)
			{
				if (Predicate(Value->AsString()))
				{
					return true;
				}
			}
		}
		return false;
	}

	void NotImplemented(const FString& What)
	{
		SpellInterpreter::Report(FString::Printf(TEXT("not implemented yet: %s"), *What), FColor::Orange);
	}

	/** The player's view: camera location and direction. */
	void GetCasterView(AActor* Caster, FVector& OutLocation, FVector& OutDirection)
	{
		FRotator Rotation = Caster->GetActorRotation();
		OutLocation = Caster->GetActorLocation();
		if (const APawn* Pawn = Cast<APawn>(Caster))
		{
			if (const APlayerController* Controller = Cast<APlayerController>(Pawn->GetController()))
			{
				Controller->GetPlayerViewPoint(OutLocation, Rotation);
			}
		}
		OutDirection = Rotation.Vector();
	}

	/** `view`, `outward`, ... seen from the point that is moved (spec §4.3). */
	FVector ResolveDirection(const FString& Name, const FVector& Point, const FSpellContext& Context)
	{
		FVector ViewLocation, ViewDirection;
		GetCasterView(Context.Caster, ViewLocation, ViewDirection);
		const FVector CasterLocation = Context.Caster->GetActorLocation();

		FVector Direction = Context.ThisFacing;
		if (Name == TEXT("view"))
		{
			Direction = ViewDirection;
		}
		else if (Name == TEXT("toward_caster"))
		{
			Direction = CasterLocation - Point;
		}
		else if (Name == TEXT("away_from_caster"))
		{
			Direction = Point - CasterLocation;
		}
		else if (Name == TEXT("toward_subject") && Context.Subject)
		{
			Direction = Context.Subject->GetActorLocation() - Point;
		}
		else if (Name == TEXT("outward"))
		{
			Direction = Point - Context.ThisLocation;
		}
		else if (Name == TEXT("inward"))
		{
			Direction = Context.ThisLocation - Point;
		}
		else if (Name == TEXT("up"))
		{
			Direction = FVector::UpVector;
		}
		else if (Name == TEXT("down"))
		{
			Direction = FVector::DownVector;
		}
		return Direction.GetSafeNormal(UE_SMALL_NUMBER, FVector::UpVector);
	}

	/** Anchor `nearest`: the closest entity within `range` of `this` that passes `filter`; the caster never counts. */
	AActor* NearestAnchor(const TSharedPtr<FJsonObject>& At, const FSpellContext& Context)
	{
		return SpellInterpreter::NearestEntity(Context, Context.ThisLocation, NumberOr(At, TEXT("range"), 1.0), ObjectOrNull(At, TEXT("filter")));
	}

	/** `at`: anchor plus optional offset, resolved in the context the spell is created in (spec §4.3). */
	FVector ResolvePlacement(const TSharedPtr<FJsonObject>& At, const FSpellContext& Context)
	{
		FVector ViewLocation, ViewDirection;
		GetCasterView(Context.Caster, ViewLocation, ViewDirection);

		const FString Anchor = At ? StringOr(At, TEXT("anchor"), TEXT("caster")) : TEXT("caster");
		FVector Location = Context.Caster->GetActorLocation();
		// the character only turns when it walks, so "in front of the caster" follows the camera
		FVector Facing = ViewDirection.GetSafeNormal2D(UE_SMALL_NUMBER, Context.Caster->GetActorForwardVector());

		if (Anchor == TEXT("wand_tip"))
		{
			// DECISION: no wand exists yet, so the "tip" is a point in front of the character's chest.
			Location += Facing * 80.0 + FVector::UpVector * 40.0;
			Facing = ViewDirection;
		}
		else if (Anchor == TEXT("aim_point"))
		{
			Location = SpellInterpreter::AimPoint(Context.Caster);
			Facing = ViewDirection;
		}
		else if (Anchor == TEXT("this"))
		{
			Location = Context.ThisLocation;
			Facing = Context.ThisFacing;
		}
		else if (Anchor == TEXT("nearest"))
		{
			// v0.3: at the closest thing found when the body appears; offsets go by its facing,
			// so forward -3 is behind it. CreateBody has already checked that there is one.
			if (const AActor* Target = NearestAnchor(At, Context))
			{
				Location = Target->GetActorLocation();
				Facing = Target->GetActorForwardVector().GetSafeNormal2D(UE_SMALL_NUMBER, Facing);
			}
		}

		if (At)
		{
			if (const TSharedPtr<FJsonObject> Offset = ObjectOrNull(At, TEXT("offset")))
			{
				Location += Facing * ToCm(NumberOr(Offset, TEXT("forward"), 0.0));
				Location += FVector::UpVector * ToCm(NumberOr(Offset, TEXT("up"), 0.0));
			}
		}
		return Location;
	}

	// --- selectors ------------------------------------------------------------------

	/** v0.3: `tags` and `states` each mean "any of these" (models read v0.2's tags_all that way anyway, C-29). */
	bool FilterAllows(const AActor* Actor, const TSharedPtr<FJsonObject>& Filter, const FSpellContext& Context)
	{
		if (!Filter)
		{
			return true;
		}
		if (Filter->HasField(TEXT("tags")) && !ListContainsAny(Filter, TEXT("tags"),
			[Actor](const FString& Tag) { return Actor->ActorHasTag(FName(*Tag)); }))
		{
			return false;
		}
		if (Filter->HasField(TEXT("states")) && !ListContainsAny(Filter, TEXT("states"),
			[Actor](const FString& State) { return USpellStateComponent::HasState(Actor, FName(*State)); }))
		{
			return false;
		}
		bool bExcludeCaster = false;
		Filter->TryGetBoolField(TEXT("exclude_caster"), bExcludeCaster);
		return !(bExcludeCaster && Actor == Context.Caster);
	}

	/** The world's entities touching a sphere: every Pawn, plus every actor with at least one tag (spec §4.7). */
	TArray<AActor*> EntitiesAround(UWorld* World, const FVector& Center, double Radius)
	{
		FCollisionObjectQueryParams ObjectTypes;
		ObjectTypes.AddObjectTypesToQuery(ECC_Pawn);
		ObjectTypes.AddObjectTypesToQuery(ECC_PhysicsBody);
		ObjectTypes.AddObjectTypesToQuery(ECC_WorldDynamic);

		TArray<FOverlapResult> Overlaps;
		World->OverlapMultiByObjectType(Overlaps, Center, FQuat::Identity, ObjectTypes, FCollisionShape::MakeSphere(Radius));

		TArray<AActor*> Entities;
		for (const FOverlapResult& Overlap : Overlaps)
		{
			if (AActor* Actor = Overlap.GetActor())
			{
				if (Actor->IsA<APawn>() || !Actor->Tags.IsEmpty())
				{
					Entities.AddUnique(Actor);
				}
			}
		}
		return Entities;
	}

	TArray<AActor*> SelectTargets(const TSharedPtr<FJsonObject>& Selector, const FSpellContext& Context)
	{
		TArray<AActor*> Candidates;
		const FString Select = StringOr(Selector, TEXT("select"), TEXT(""));
		if (Select == TEXT("subject") && Context.Subject)
		{
			Candidates.Add(Context.Subject);
		}
		else if (Select == TEXT("occupants"))
		{
			Candidates = Context.Occupants;
		}
		else if (Select == TEXT("caster"))
		{
			Candidates.Add(Context.Caster);
		}
		else if (Select == TEXT("area"))
		{
			// around the body, or around what it hit (a projectile is there when it hits; a ray moves `this` to the hit)
			Candidates = EntitiesAround(Context.World, Context.ThisLocation, ToCm(NumberOr(Selector, TEXT("radius"), 1.0)));
		}
		else if (Select == TEXT("nearest"))
		{
			Candidates = EntitiesAround(Context.World, Context.ThisLocation, ToCm(NumberOr(Selector, TEXT("range"), 0.0)));
		}

		const TSharedPtr<FJsonObject> Filter = ObjectOrNull(Selector, TEXT("filter"));
		TArray<AActor*> Targets = Candidates.FilterByPredicate([&](const AActor* Actor) { return IsValid(Actor) && FilterAllows(Actor, Filter, Context); });

		if (Select == TEXT("nearest") && Targets.Num() > 1)
		{
			Targets.Sort([&Context](const AActor& A, const AActor& B)
			{
				return FVector::DistSquared(A.GetActorLocation(), Context.ThisLocation) < FVector::DistSquared(B.GetActorLocation(), Context.ThisLocation);
			});
			Targets.SetNum(1);
		}
		return Targets;
	}

	// --- effects --------------------------------------------------------------------

	/** Share of a zone effect that reaches this actor: 1 at the centre, 0 at the edge with linear falloff. */
	double FalloffAt(const AActor* Target, const FSpellContext& Context)
	{
		if (Context.FalloffRadius <= 0.0)
		{
			return 1.0;
		}
		const double Distance = FVector::Dist(Target->GetActorLocation(), Context.ThisLocation);
		return FMath::Clamp(1.0 - Distance / Context.FalloffRadius, 0.0, 1.0);
	}

	void ApplyDamage(const TSharedPtr<FJsonObject>& Effect, const TSharedPtr<FJsonObject>& Spell, AActor* Target, const FSpellContext& Context)
	{
		const TSharedPtr<FJsonObject> Style = ObjectOrNull(Spell, TEXT("style"));
		const FString Element = Style ? StringOr(Style, TEXT("element"), TEXT("neutral")) : TEXT("neutral");

		double Amount = NumberOr(Effect, TEXT("amount"), 0.0) * FalloffAt(Target, Context);
		// spec §5.3; DECISION: the bonus is double damage, chaining to touching entities comes later
		if (Element == TEXT("lightning") && (USpellStateComponent::HasState(Target, TEXT("wet")) || Target->ActorHasTag(TEXT("Conductive"))))
		{
			Amount *= 2.0;
		}

		USpellHealthComponent::Damage(Target, Amount, Context.Caster, Target->GetActorLocation());
		SpellInterpreter::Report(FString::Printf(TEXT("damage %.0f (%s) -> %s"), Amount, *Element, *Target->GetActorNameOrLabel()), FColor::Red);
		DrawDebugString(Context.World, Target->GetActorLocation() + FVector::UpVector * 100.0, FString::Printf(TEXT("-%.0f"), Amount), nullptr, FColor::Red, 1.5f);
		USpellStateComponent::ReactToElement(Target, Element);
	}

	void ApplyHeal(const TSharedPtr<FJsonObject>& Effect, AActor* Target, const FSpellContext& Context)
	{
		const double Amount = NumberOr(Effect, TEXT("amount"), 0.0) * FalloffAt(Target, Context);
		USpellHealthComponent::Heal(Target, Amount, Context.Caster);
		SpellFx::Heal(Target);
		SpellInterpreter::Report(FString::Printf(TEXT("heal %.0f -> %s"), Amount, *Target->GetActorNameOrLabel()), FColor::Green);
		DrawDebugString(Context.World, Target->GetActorLocation() + FVector::UpVector * 100.0, FString::Printf(TEXT("+%.0f"), Amount), nullptr, FColor::Green, 1.5f);
	}

	void ApplyKill(AActor* Target)
	{
		SpellInterpreter::Report(FString::Printf(TEXT("kill -> %s"), *Target->GetActorNameOrLabel()), FColor::Red);
		// DECISION: the spec leaves the meaning of kill to the engine: the target's own death if it has one
		if (ICombatDamageable* Damageable = Cast<ICombatDamageable>(Target))
		{
			Damageable->HandleDeath();
		}
		else
		{
			Target->Destroy();
		}
	}

	/** `to` of teleport and carry; false if it names nothing right now. */
	bool ResolveDestination(const FString& To, const FSpellContext& Context, FVector& OutLocation)
	{
		if (To == TEXT("caster"))
		{
			OutLocation = Context.Caster->GetActorLocation();
		}
		else if (To == TEXT("this"))
		{
			OutLocation = Context.ThisLocation;
		}
		else if (To == TEXT("aim_point"))
		{
			OutLocation = SpellInterpreter::AimPoint(Context.Caster);
		}
		else if (To == TEXT("subject") && Context.Subject)
		{
			OutLocation = Context.Subject->GetActorLocation();
		}
		else
		{
			return false;
		}
		return true;
	}

	void ApplyTeleport(const TSharedPtr<FJsonObject>& Effect, AActor* Target, const FSpellContext& Context)
	{
		const FString To = StringOr(Effect, TEXT("to"), TEXT(""));
		FVector Destination;
		if (!ResolveDestination(To, Context, Destination))
		{
			SpellInterpreter::Report(FString::Printf(TEXT("teleport: nothing at '%s'"), *To), FColor::Silver);
			return;
		}
		const FVector From = Target->GetActorLocation();
		if (Target->TeleportTo(Destination, Target->GetActorRotation()))
		{
			SpellFx::Teleport(Context.World, From, Target->GetActorLocation());
			SpellInterpreter::Report(FString::Printf(TEXT("teleport -> %s to %s"), *Target->GetActorNameOrLabel(), *To), FColor::Magenta);
		}
		else
		{
			SpellInterpreter::Report(FString::Printf(TEXT("teleport: no room for %s at %s"), *Target->GetActorNameOrLabel(), *To), FColor::Silver);
		}
	}

	void ApplyCarry(const TSharedPtr<FJsonObject>& Effect, AActor* Target, const FSpellContext& Context)
	{
		const FString To = StringOr(Effect, TEXT("to"), TEXT("caster"));
		FVector Destination;
		if (!ResolveDestination(To, Context, Destination))
		{
			return;
		}
		// DECISION: `wobble` is purely visual and left out for now
		USpellCarryComponent::StartCarry(Target, To == TEXT("caster") ? Context.Caster : nullptr, Destination,
			ToCm(NumberOr(Effect, TEXT("speed"), 1.0)),
			ToCm(NumberOr(Effect, TEXT("lift"), 0.0)),
			ToCm(NumberOr(Effect, TEXT("stop_distance"), 0.5)));
		SpellInterpreter::Report(FString::Printf(TEXT("carry -> %s to %s"), *Target->GetActorNameOrLabel(), *To), FColor::Cyan);
	}

	/** Runs Undo after Seconds, unless the actor is gone by then. */
	void AfterSeconds(AActor* Target, double Seconds, TFunction<void(AActor*)> Undo)
	{
		FTimerHandle Timer;
		TWeakObjectPtr<AActor> WeakTarget = Target;
		Target->GetWorldTimerManager().SetTimer(Timer, FTimerDelegate::CreateLambda([WeakTarget, Undo]()
		{
			if (AActor* Alive = WeakTarget.Get())
			{
				Undo(Alive);
			}
		}), static_cast<float>(Seconds), false);
	}

	void ApplyModifyProperty(const TSharedPtr<FJsonObject>& Effect, AActor* Target)
	{
		const FString Property = StringOr(Effect, TEXT("property"), TEXT(""));
		const double Factor = NumberOr(Effect, TEXT("factor"), 1.0);
		const double Duration = NumberOr(Effect, TEXT("duration"), 1.0);
		const ACharacter* Character = Cast<ACharacter>(Target);
		UCharacterMovementComponent* Movement = Character ? Character->GetCharacterMovement() : nullptr;

		// DECISION: changes are multiplied and divided back, so overlapping ones add up correctly.
		// Physics objects have no gravity or speed factor, so those two only work on characters.
		if (Property == TEXT("scale"))
		{
			Target->SetActorScale3D(Target->GetActorScale3D() * Factor);
			AfterSeconds(Target, Duration, [Factor](AActor* Alive) { Alive->SetActorScale3D(Alive->GetActorScale3D() / Factor); });
		}
		else if (Property == TEXT("mass"))
		{
			const auto ScaleMass = [](AActor* Actor, double By)
			{
				TArray<UPrimitiveComponent*> Parts;
				Actor->GetComponents(Parts);
				for (UPrimitiveComponent* Part : Parts)
				{
					if (Part->IsSimulatingPhysics())
					{
						Part->SetMassScale(NAME_None, Part->GetMassScale() * By);
					}
				}
			};
			ScaleMass(Target, Factor);
			AfterSeconds(Target, Duration, [ScaleMass, Factor](AActor* Alive) { ScaleMass(Alive, 1.0 / Factor); });
		}
		else if (Property == TEXT("gravity") && Movement)
		{
			Movement->GravityScale *= Factor;
			AfterSeconds(Target, Duration, [Factor](AActor* Alive) { Cast<ACharacter>(Alive)->GetCharacterMovement()->GravityScale /= Factor; });
		}
		else if (Property == TEXT("speed") && Movement)
		{
			Movement->MaxWalkSpeed *= Factor;
			AfterSeconds(Target, Duration, [Factor](AActor* Alive) { Cast<ACharacter>(Alive)->GetCharacterMovement()->MaxWalkSpeed /= Factor; });
		}
		else
		{
			SpellInterpreter::Report(FString::Printf(TEXT("modify_property: %s has no effect on %s"), *Property, *Target->GetActorNameOrLabel()), FColor::Silver);
			return;
		}
		SpellInterpreter::Report(FString::Printf(TEXT("%s x%.2f for %.1f s -> %s"), *Property, Factor, Duration, *Target->GetActorNameOrLabel()), FColor::Cyan);
	}

	void ApplyImpulse(const TSharedPtr<FJsonObject>& Effect, AActor* Target, const FSpellContext& Context)
	{
		const FString DirectionName = StringOr(Effect, TEXT("direction"), TEXT("view"));
		const FVector Direction = ResolveDirection(DirectionName, Target->GetActorLocation(), Context);
		// DECISION: strength is a velocity change in m/s, so heavy and light objects fly the same;
		// the mass limit (spec §5.4) comes later.
		const double Strength = NumberOr(Effect, TEXT("strength"), 0.0) * FalloffAt(Target, Context);
		const FVector Velocity = Direction * ToCm(Strength);

		// spec §5.3: a strong blow shatters what is frozen or petrified
		const bool bBrittle = USpellStateComponent::HasState(Target, TEXT("frozen")) || USpellStateComponent::HasState(Target, TEXT("petrified"));
		if (bBrittle && Strength >= 12.0 && Target->ActorHasTag(TEXT("Destructible")))
		{
			SpellInterpreter::Report(FString::Printf(TEXT("shatter -> %s"), *Target->GetActorNameOrLabel()), FColor::Yellow);
			Target->Destroy();
			return;
		}

		if (ACharacter* Character = Cast<ACharacter>(Target))
		{
			Character->LaunchCharacter(Velocity, true, true);
		}
		else
		{
			TArray<UPrimitiveComponent*> Primitives;
			Target->GetComponents(Primitives);
			for (UPrimitiveComponent* Primitive : Primitives)
			{
				if (Primitive->IsSimulatingPhysics())
				{
					Primitive->AddImpulse(Velocity, NAME_None, true);
				}
			}
		}
		SpellInterpreter::Report(FString::Printf(TEXT("impulse %s %.1f m/s -> %s"), *DirectionName, Velocity.Size() / 100.0, *Target->GetActorNameOrLabel()), FColor::Cyan);
		if (SpellFx::DebugDraw()) DrawDebugDirectionalArrow(Context.World, Target->GetActorLocation(), Target->GetActorLocation() + Velocity * 0.2, 40.f, FColor::Cyan, false, 1.5f, 0, 3.f);
	}

	/**
	 *  Decision 8 (Artem, 07.11.2026): `area` and `occupants` include the caster only for some effects,
	 *  listed in vocab.INCLUDES_CASTER and exported to runtime.json.
	 */
	bool IncludesCaster(const FString& Effect)
	{
		const FSpellData* Data = FSpellData::Get();
		const FSpellJson* List = Data ? Data->Runtime->Find(TEXT("includes_caster")) : nullptr;
		return List && List->Items.ContainsByPredicate([&Effect](const TSharedPtr<FSpellJson>& Item) { return Item->String == Effect; });
	}

	/**
	 *  What an effect can act on at all; the rest it ignores. In v0.2 the validator demanded a filter
	 *  for this (required_filter); since v0.3 it's the engine's job (decision 5).
	 */
	bool EffectFits(const FString& Effect, const AActor* Target, const FSpellContext& Context)
	{
		if (Effect == TEXT("destroy"))
		{
			return Target->ActorHasTag(TEXT("Destructible")) || Target->ActorHasTag(TEXT("Attack")); // destroy also dispels attacks
		}
		if (Effect == TEXT("kill"))
		{
			return Target->ActorHasTag(TEXT("Creature"));
		}
		if (Effect == TEXT("teleport"))
		{
			return Target == Context.Caster || Target->ActorHasTag(TEXT("Creature")) || Target->ActorHasTag(TEXT("Movable"));
		}
		return true;
	}

	void ApplyEffect(const TSharedPtr<FJsonObject>& Effect, const TSharedPtr<FJsonObject>& Spell, const FSpellContext& Context)
	{
		const FString Name = StringOr(Effect, TEXT("effect"), TEXT(""));
		const TSharedPtr<FJsonObject> Selector = ObjectOrNull(Effect, TEXT("target"));
		if (!Selector)
		{
			return;
		}
		const FString Select = StringOr(Selector, TEXT("select"), TEXT(""));
		if (Select == TEXT("area") && Name != TEXT("heal") && Name != TEXT("remove_state"))
		{
			SpellFx::Explosion(Context.World, Context.ThisLocation, ToCm(NumberOr(Selector, TEXT("radius"), 1.0)), Spell);
		}
		const bool bSpareCaster = (Select == TEXT("area") || Select == TEXT("occupants")) && !IncludesCaster(Name);
		const TArray<AActor*> Targets = SelectTargets(Selector, Context).FilterByPredicate([&](const AActor* Target)
		{
			return !(bSpareCaster && Target == Context.Caster) && EffectFits(Name, Target, Context);
		});
		if (Targets.IsEmpty())
		{
			// say what was there, so a spell that "does nothing" can be told apart from one that missed
			FString Seen = Context.Subject ? TEXT(", subject ") + Context.Subject->GetActorNameOrLabel() : FString();
			SpellInterpreter::Report(FString::Printf(TEXT("%s: no valid target (%s%s)"), *Name, *Select, *Seen), FColor::Silver);
		}
		for (AActor* Target : Targets)
		{
			if (Name == TEXT("damage"))
			{
				ApplyDamage(Effect, Spell, Target, Context);
			}
			else if (Name == TEXT("impulse"))
			{
				ApplyImpulse(Effect, Target, Context);
			}
			else if (Name == TEXT("destroy"))
			{
				SpellInterpreter::Report(FString::Printf(TEXT("destroy -> %s"), *Target->GetActorNameOrLabel()), FColor::Yellow);
				SpellFx::Vanish(Context.World, Target->GetActorLocation(), FColor(140, 90, 45));
				Target->Destroy();
			}
			else if (Name == TEXT("heal"))
			{
				ApplyHeal(Effect, Target, Context);
			}
			else if (Name == TEXT("kill"))
			{
				ApplyKill(Target);
			}
			else if (Name == TEXT("apply_state"))
			{
				USpellStateComponent::ApplyState(Target, FName(*StringOr(Effect, TEXT("state"), TEXT(""))), NumberOr(Effect, TEXT("duration"), 1.0));
			}
			else if (Name == TEXT("remove_state"))
			{
				USpellStateComponent::RemoveState(Target, FName(*StringOr(Effect, TEXT("state"), TEXT(""))));
			}
			else if (Name == TEXT("teleport"))
			{
				ApplyTeleport(Effect, Target, Context);
			}
			else if (Name == TEXT("carry"))
			{
				ApplyCarry(Effect, Target, Context);
			}
			else if (Name == TEXT("modify_property"))
			{
				ApplyModifyProperty(Effect, Target);
			}
			else
			{
				NotImplemented(FString::Printf(TEXT("effect %s"), *Name));
				return;
			}
		}
	}

	// --- bodies ---------------------------------------------------------------------

	void CreateBody(const TSharedPtr<FJsonObject>& Spell, const FSpellContext& Parent);

	/**
	 *  The direction a ray or projectile leaves in. `view` means toward the aim point: the body
	 *  starts at the character, not at the camera, so flying parallel to the camera would miss
	 *  what the middle of the screen shows.
	 */
	FVector BodyDirection(const TSharedPtr<FJsonObject>& Body, const FVector& Origin, const FSpellContext& Parent)
	{
		const FString Name = StringOr(Body, TEXT("direction"), TEXT("view"));
		// v0.3.1: `forward` is what leaving the direction out means
		if (Name == TEXT("view") || Name == TEXT("forward"))
		{
			const FVector ToAim = SpellInterpreter::AimPoint(Parent.Caster) - Origin;
			if (!ToAim.IsNearlyZero(1.0))
			{
				return ToAim.GetSafeNormal();
			}
		}
		return ResolveDirection(Name, Origin, Parent);
	}

	void CreateSelf(const TSharedPtr<FJsonObject>& Spell, const FSpellContext& Parent)
	{
		FSpellContext Context;
		Context.World = Parent.World;
		Context.Caster = Parent.Caster;
		Context.ThisActor = Parent.Caster;
		Context.ThisLocation = Parent.Caster->GetActorLocation();
		Context.ThisFacing = Parent.Caster->GetActorForwardVector();
		SpellInterpreter::RunTriggers(Spell, TEXT("start"), Context);
	}

	void CreateRay(const TSharedPtr<FJsonObject>& Spell, const TSharedPtr<FJsonObject>& Body, const FSpellContext& Parent)
	{
		FSpellContext Context;
		Context.World = Parent.World;
		Context.Caster = Parent.Caster;
		Context.ThisLocation = ResolvePlacement(ObjectOrNull(Body, TEXT("at")), Parent);
		Context.ThisFacing = BodyDirection(Body, Context.ThisLocation, Parent);

		const FVector Start = Context.ThisLocation;
		const FVector End = Start + Context.ThisFacing * ToCm(NumberOr(Body, TEXT("range"), 1.0));
		const FColor Color = SpellInterpreter::SpellColor(Spell);

		FHitResult Hit;
		FCollisionQueryParams Params(TEXT("SpellRay"), false, Parent.Caster);
		const bool bHit = Parent.World->LineTraceSingleByChannel(Hit, Start, End, ECC_Visibility, Params);
		SpellFx::Ray(Parent.World, Start, bHit ? Hit.ImpactPoint : End, Spell);
		if (SpellFx::DebugDraw())
		{
			DrawDebugLine(Parent.World, Start, bHit ? Hit.Location : End, Color, false, 1.5f, 0, 2.f);
		}
		if (bHit)
		{
			Context.Subject = Hit.GetActor();
			Context.ThisLocation = Hit.ImpactPoint; // `this` and `area` mean where it hit
			SpellInterpreter::RunTriggers(Spell, TEXT("hit"), Context);
		}
		else
		{
			SpellInterpreter::Report(TEXT("ray hit nothing"), FColor::Silver);
		}
	}

	/**
	 *  The entity budget as an engine limit (v0.3.1, item 3): how many more bodies this caster may
	 *  have alive right now. DECISION: per caster, not per cast, so no cast id has to travel through
	 *  spawns; and a body over the limit is simply not created, rather than removing the oldest.
	 */
	int32 RoomForBodies(AActor* Caster, const FString& Type, int32 Wanted)
	{
		const FSpellData* Data = FSpellData::Get();
		const FSpellJson* BudgetValue = Data ? Data->Runtime->Find(TEXT("entity_budget")) : nullptr;
		const int32 Budget = BudgetValue ? static_cast<int32>(BudgetValue->Number) : 32;
		const int32 Room = FMath::Clamp(Budget - USpellTriggerComponent::LiveBodiesOf(Caster), 0, Wanted);
		if (Room < Wanted)
		{
			SpellInterpreter::Report(FString::Printf(TEXT("entity budget: %d of %d %s created, %d bodies alive is the limit"),
				Room, Wanted, *Type, Budget), FColor::Orange);
		}
		return Room;
	}

	void CreateProjectile(const TSharedPtr<FJsonObject>& Spell, const TSharedPtr<FJsonObject>& Body, const FSpellContext& Parent)
	{
		const FVector Origin = ResolvePlacement(ObjectOrNull(Body, TEXT("at")), Parent);
		const FVector Direction = BodyDirection(Body, Origin, Parent);
		const double Speed = ToCm(NumberOr(Body, TEXT("speed"), 1.0));
		// v0.3: the count lives in the formation; without one there's one projectile
		const TSharedPtr<FJsonObject> Formation = ObjectOrNull(Body, TEXT("formation"));
		const FString Kind = Formation ? StringOr(Formation, TEXT("kind"), TEXT("")) : TEXT("");
		const int32 Count = Formation ? FMath::Max(1, static_cast<int32>(NumberOr(Formation, TEXT("count"), 1.0))) : 1;

		const FVector Forward = Direction.GetSafeNormal2D(UE_SMALL_NUMBER, FVector::ForwardVector);
		const FVector Right = FVector::CrossProduct(FVector::UpVector, Forward);

		FActorSpawnParameters Params;
		Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;

		// the formation is laid out for Count, so a capped one keeps its spacing
		const int32 Room = RoomForBodies(Parent.Caster, TEXT("projectiles"), Count);
		TArray<ASpellProjectile*> Projectiles;
		for (int32 Index = 0; Index < Room; ++Index)
		{
			FVector Location = Origin;
			FVector Heading = Direction;
			const double FromCenter = Index - (Count - 1) * 0.5;

			if (Kind == TEXT("ring"))
			{
				const double Angle = UE_DOUBLE_TWO_PI * Index / Count;
				Location += (Forward * FMath::Cos(Angle) + Right * FMath::Sin(Angle)) * ToCm(NumberOr(Formation, TEXT("radius"), 1.0));
			}
			else if (Kind == TEXT("line"))
			{
				Location += Right * FromCenter * ToCm(NumberOr(Formation, TEXT("spacing"), 1.0));
			}
			else if (Kind == TEXT("fan") && Count > 1)
			{
				Heading = Direction.RotateAngleAxis(NumberOr(Formation, TEXT("angle"), 10.0) * FromCenter / (Count - 1), FVector::UpVector);
			}
			else if (Kind == TEXT("random"))
			{
				Location += FMath::VRand() * FMath::FRand() * ToCm(NumberOr(Formation, TEXT("radius"), 1.0));
			}

			if (ASpellProjectile* Projectile = Parent.World->SpawnActor<ASpellProjectile>(Location, Heading.Rotation(), Params))
			{
				for (ASpellProjectile* Sibling : Projectiles)
				{
					Sibling->IgnoreSibling(Projectile);
					Projectile->IgnoreSibling(Sibling);
				}
				Projectiles.Add(Projectile);
				Projectile->Launch(Spell, Body, Parent.Caster, Heading * Speed, Parent);
			}
		}
	}

	/** An orb, a barrier or a zone: a body that stays in the world. */
	void CreateLastingBody(const TSharedPtr<FJsonObject>& Spell, const TSharedPtr<FJsonObject>& Body, const FSpellContext& Parent)
	{
		if (RoomForBodies(Parent.Caster, StringOr(Body, TEXT("type"), TEXT("body")), 1) == 0)
		{
			return;
		}
		FActorSpawnParameters Params;
		Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;

		const FVector Location = ResolvePlacement(ObjectOrNull(Body, TEXT("at")), Parent);
		const FRotator Rotation = Parent.ThisFacing.GetSafeNormal2D(UE_SMALL_NUMBER, FVector::ForwardVector).Rotation();
		if (ASpellBody* Lasting = Parent.World->SpawnActor<ASpellBody>(Location, Rotation, Params))
		{
			Lasting->Setup(Spell, Body, Parent.Caster);
		}
	}

	// --- shapes (spec §4.2) -----------------------------------------------------------

	/** Radius of a sphere around the origin that contains the whole shape, in cm. */
	double ShapeReach(const TSharedPtr<FJsonObject>& Shape)
	{
		const FString Kind = StringOr(Shape, TEXT("kind"), TEXT(""));
		if (Kind == TEXT("cone") || Kind == TEXT("line"))
		{
			return ToCm(NumberOr(Shape, TEXT("length"), 1.0));
		}
		if (Kind == TEXT("box"))
		{
			return 0.5 * ToCm(FVector(NumberOr(Shape, TEXT("width"), 1.0), NumberOr(Shape, TEXT("height"), 1.0), NumberOr(Shape, TEXT("depth"), 1.0)).Size());
		}
		if (Kind == TEXT("ring"))
		{
			return ToCm(NumberOr(Shape, TEXT("outer"), 1.0));
		}
		return ToCm(NumberOr(Shape, TEXT("radius"), 1.0));
	}

	/**
	 *  DECISION: a sphere counts whatever touches it. The other shapes test the actor's origin,
	 *  which is simple but misses large actors whose origin is outside. Flat shapes (ring, disc)
	 *  reach 2 m up and down, since they have no height of their own.
	 */
	bool IsInsideShape(const TSharedPtr<FJsonObject>& Shape, const AActor* Actor, const FVector& Origin, const FVector& Facing)
	{
		const FString Kind = StringOr(Shape, TEXT("kind"), TEXT(""));
		if (Kind == TEXT("sphere"))
		{
			return true;
		}

		constexpr double FlatReach = 200.0;
		const FVector Offset = Actor->GetActorLocation() - Origin;
		const FVector Local = FRotationMatrix::MakeFromX(Facing).InverseTransformVector(Offset);
		const double Flat = FVector2D(Offset.X, Offset.Y).Size();

		if (Kind == TEXT("cone"))
		{
			const double HalfAngle = FMath::DegreesToRadians(NumberOr(Shape, TEXT("angle"), 10.0) * 0.5);
			return Offset.Size() <= ToCm(NumberOr(Shape, TEXT("length"), 1.0))
				&& FVector::DotProduct(Offset.GetSafeNormal(), Facing) >= FMath::Cos(HalfAngle);
		}
		if (Kind == TEXT("box"))
		{
			return FMath::Abs(Local.X) <= ToCm(NumberOr(Shape, TEXT("depth"), 1.0)) * 0.5
				&& FMath::Abs(Local.Y) <= ToCm(NumberOr(Shape, TEXT("width"), 1.0)) * 0.5
				&& FMath::Abs(Local.Z) <= ToCm(NumberOr(Shape, TEXT("height"), 1.0)) * 0.5;
		}
		if (Kind == TEXT("line"))
		{
			const double HalfWidth = ToCm(NumberOr(Shape, TEXT("width"), 1.0)) * 0.5;
			return Local.X >= 0.0 && Local.X <= ToCm(NumberOr(Shape, TEXT("length"), 1.0))
				&& FMath::Abs(Local.Y) <= HalfWidth && FMath::Abs(Local.Z) <= HalfWidth;
		}
		if (Kind == TEXT("ring"))
		{
			return Flat >= ToCm(NumberOr(Shape, TEXT("inner"), 0.0)) && Flat <= ToCm(NumberOr(Shape, TEXT("outer"), 1.0))
				&& FMath::Abs(Offset.Z) <= FlatReach;
		}
		if (Kind == TEXT("disc"))
		{
			return Flat <= ToCm(NumberOr(Shape, TEXT("radius"), 1.0)) && FMath::Abs(Offset.Z) <= FlatReach;
		}
		return false;
	}

	void DrawShape(UWorld* World, const TSharedPtr<FJsonObject>& Shape, const FVector& Origin, const FVector& Facing, const FColor& Color, float Seconds = 1.5f)
	{
		const FString Kind = StringOr(Shape, TEXT("kind"), TEXT(""));
		const FQuat Rotation = FRotationMatrix::MakeFromX(Facing).ToQuat();
		const float Reach = static_cast<float>(ShapeReach(Shape));

		if (Kind == TEXT("cone"))
		{
			const float HalfAngle = FMath::DegreesToRadians(static_cast<float>(NumberOr(Shape, TEXT("angle"), 10.0)) * 0.5f);
			DrawDebugCone(World, Origin, Facing, Reach, HalfAngle, HalfAngle, 16, Color, false, Seconds, 0, 2.f);
		}
		else if (Kind == TEXT("box"))
		{
			const FVector Extent = 0.5 * ToCm(1.0) * FVector(NumberOr(Shape, TEXT("depth"), 1.0), NumberOr(Shape, TEXT("width"), 1.0), NumberOr(Shape, TEXT("height"), 1.0));
			DrawDebugBox(World, Origin, Extent, Rotation, Color, false, Seconds, 0, 2.f);
		}
		else if (Kind == TEXT("line"))
		{
			const double HalfWidth = ToCm(NumberOr(Shape, TEXT("width"), 1.0)) * 0.5;
			const FVector Extent(Reach * 0.5, HalfWidth, HalfWidth);
			DrawDebugBox(World, Origin + Facing * Reach * 0.5, Extent, Rotation, Color, false, Seconds, 0, 2.f);
		}
		else if (Kind == TEXT("ring") || Kind == TEXT("disc"))
		{
			DrawDebugCircle(World, Origin, Reach, 32, Color, false, Seconds, 0, 2.f, FVector::YAxisVector, FVector::XAxisVector, false);
			if (Kind == TEXT("ring"))
			{
				DrawDebugCircle(World, Origin, static_cast<float>(ToCm(NumberOr(Shape, TEXT("inner"), 0.0))), 32, Color, false, Seconds, 0, 2.f, FVector::YAxisVector, FVector::XAxisVector, false);
			}
		}
		else
		{
			DrawDebugSphere(World, Origin, Reach, 24, Color, false, Seconds, 0, 2.f);
		}
	}

	/** `burst`: hits everything in its shape once, right away (v0.2's zone with duration 0). */
	void CreateBurst(const TSharedPtr<FJsonObject>& Spell, const TSharedPtr<FJsonObject>& Body, const FSpellContext& Parent)
	{
		const TSharedPtr<FJsonObject> Shape = ObjectOrNull(Body, TEXT("shape"));
		if (!Shape)
		{
			return;
		}

		const double Reach = ShapeReach(Shape);

		FSpellContext Context;
		Context.World = Parent.World;
		Context.Caster = Parent.Caster;
		Context.ThisLocation = ResolvePlacement(ObjectOrNull(Body, TEXT("at")), Parent);
		Context.ThisFacing = Parent.ThisFacing;
		Context.FalloffRadius = StringOr(Body, TEXT("falloff"), TEXT("none")) == TEXT("linear") ? Reach : 0.0;

		Context.Occupants = SpellInterpreter::OccupantsOf(Parent.World, Shape, Context.ThisLocation, Context.ThisFacing);

		SpellFx::Burst(Parent.World, Context.ThisLocation, Context.ThisFacing, Shape, Spell);
		if (SpellFx::DebugDraw())
		{
			DrawShape(Parent.World, Shape, Context.ThisLocation, Context.ThisFacing, SpellInterpreter::SpellColor(Spell));
		}
		if (SpellFx::DebugDraw() && !SpellInterpreter::LookOf(Spell).IsEmpty())
		{
			SpellInterpreter::DrawLook(Parent.World, SpellInterpreter::LookOf(Spell), Context.ThisLocation, Context.ThisFacing, Reach, SpellInterpreter::SpellColor(Spell), 1.5f);
		}
		SpellInterpreter::RunTriggers(Spell, TEXT("start"), Context);
	}

	void CreateBody(const TSharedPtr<FJsonObject>& Spell, const FSpellContext& Parent)
	{
		const TSharedPtr<FJsonObject> Body = ObjectOrNull(Spell, TEXT("body"));
		if (!Body)
		{
			return;
		}
		const FString Type = StringOr(Body, TEXT("type"), TEXT(""));
		const TSharedPtr<FJsonObject> At = ObjectOrNull(Body, TEXT("at"));
		if (At && StringOr(At, TEXT("anchor"), TEXT("")) == TEXT("nearest") && !NearestAnchor(At, Parent))
		{
			// DECISION: nothing in range to place it at, so this body doesn't appear (Elden Ring breakdown)
			SpellInterpreter::Report(FString::Printf(TEXT("%s: nothing in range to place it at"), *Type), FColor::Silver);
			return;
		}
		if (Type == TEXT("self"))
		{
			CreateSelf(Spell, Parent);
		}
		else if (Type == TEXT("ray"))
		{
			CreateRay(Spell, Body, Parent);
		}
		else if (Type == TEXT("projectile"))
		{
			CreateProjectile(Spell, Body, Parent);
		}
		else if (Type == TEXT("burst"))
		{
			CreateBurst(Spell, Body, Parent);
		}
		else if (Type == TEXT("zone") || Type == TEXT("orb") || Type == TEXT("barrier"))
		{
			CreateLastingBody(Spell, Body, Parent);
		}
		else
		{
			NotImplemented(FString::Printf(TEXT("body %s"), *Type));
		}
	}

	// --- console command --------------------------------------------------------------

	/** The running game's world; the given one can be the editor's when called from outside the game. */
	UWorld* FindPlayWorld(UWorld* Given)
	{
		if (Given && Given->IsGameWorld())
		{
			return Given;
		}
		for (const FWorldContext& WorldContext : GEngine->GetWorldContexts())
		{
			if (WorldContext.WorldType == EWorldType::PIE || WorldContext.WorldType == EWorldType::Game)
			{
				return WorldContext.World();
			}
		}
		return nullptr;
	}

	void CastCommand(const TArray<FString>& Args, UWorld* GivenWorld)
	{
		if (Args.Num() != 1)
		{
			SpellInterpreter::Report(TEXT("usage: Spell.Cast <fixture name>, e.g. Spell.Cast bombarda"), FColor::Orange);
			return;
		}
		UWorld* World = FindPlayWorld(GivenWorld);
		const APlayerController* Controller = World ? World->GetFirstPlayerController() : nullptr;
		APawn* Caster = Controller ? Controller->GetPawn() : nullptr;
		if (!Caster)
		{
			SpellInterpreter::Report(TEXT("Spell.Cast needs a running game (press Play first)"), FColor::Orange);
			return;
		}
		SpellInterpreter::CastFixture(Args[0], Caster);
	}

	FAutoConsoleCommandWithWorldAndArgs GCastCommand(
		TEXT("Spell.Cast"),
		TEXT("Casts a spell from data/fixtures/valid or else from experiments/corpus/references, e.g. Spell.Cast bombarda"),
		FConsoleCommandWithWorldAndArgsDelegate::CreateStatic(&CastCommand));
}

FString SpellInterpreter::FixtureDir()
{
	return FPaths::ConvertRelativePathToFull(FPaths::Combine(FPaths::ProjectDir(), TEXT("../data/fixtures/valid")));
}

FString SpellInterpreter::ReferenceDir()
{
	return FPaths::ConvertRelativePathToFull(FPaths::Combine(FPaths::ProjectDir(), TEXT("../experiments/corpus/references")));
}

TSharedPtr<FJsonObject> SpellInterpreter::LoadFixture(const FString& Name)
{
	const FString FileName = Name + TEXT(".json");
	FString Path = FixtureDir() / FileName;

	if (!FPaths::FileExists(Path))
	{
		Path = ReferenceDir() / FileName;
	}

	FString Text;
	if (!FFileHelper::LoadFileToString(Text, *Path))
	{
		Report(FString::Printf(TEXT("no such fixture: %s"), *Path), FColor::Orange);
		return nullptr;
	}

	TSharedPtr<FJsonObject> Spell;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Text);
	if (!FJsonSerializer::Deserialize(Reader, Spell) || !Spell)
	{
		Report(FString::Printf(TEXT("not valid JSON: %s"), *Path), FColor::Orange);
		return nullptr;
	}
	return Spell;
}

void SpellInterpreter::CastSpell(const TSharedPtr<FJsonObject>& Spell, AActor* Caster)
{
	FSpellContext Context;
	Context.World = Caster->GetWorld();
	Context.Caster = Caster;
	Context.ThisLocation = Caster->GetActorLocation();
	FVector ViewLocation;
	GetCasterView(Caster, ViewLocation, Context.ThisFacing);
	CreateBody(Spell, Context);
}

void SpellInterpreter::CastNamed(const TSharedPtr<FJsonObject>& Spell, const FString& Name, AActor* Caster)
{
	if (!USpellTriggerComponent::TryRecast(Name, Caster))
	{
		Report(FString::Printf(TEXT("cast %s"), *Name), SpellColor(Spell));
		CastSpell(Spell, Caster);
	}
}

void SpellInterpreter::CastFixture(const FString& Name, AActor* Caster)
{
	if (const TSharedPtr<FJsonObject> Spell = LoadFixture(Name))
	{
		CastNamed(Spell, StringOr(Spell, TEXT("name"), Name), Caster);
	}
}

FVector SpellInterpreter::AimPoint(AActor* Caster)
{
	FVector ViewLocation, ViewDirection;
	GetCasterView(Caster, ViewLocation, ViewDirection);

	FHitResult Hit;
	const FVector End = ViewLocation + ViewDirection * ToCm(100.0);
	FCollisionQueryParams Params(TEXT("SpellAim"), false, Caster);
	return Caster->GetWorld()->LineTraceSingleByChannel(Hit, ViewLocation, End, ECC_Visibility, Params) ? Hit.Location : End;
}

TSharedPtr<FJsonObject> SpellInterpreter::BodyOf(const TSharedPtr<FJsonObject>& Spell)
{
	return Spell ? ObjectOrNull(Spell, TEXT("body")) : nullptr;
}

TSharedPtr<FJsonValue> SpellInterpreter::EventOf(const TSharedPtr<FJsonObject>& Spell, const FString& Event)
{
	const TSharedPtr<FJsonObject> Body = BodyOf(Spell);
	return Body ? Body->TryGetField(TEXT("on_") + Event) : nullptr;
}

void SpellInterpreter::RunTriggers(const TSharedPtr<FJsonObject>& Spell, const FString& Event, const FSpellContext& Context)
{
	const TSharedPtr<FJsonValue> Field = EventOf(Spell, Event);
	if (!Field)
	{
		return;
	}
	// v0.3: an event is a list of actions, or an object whose `do` holds them (on_after, on_every, ...)
	const TArray<TSharedPtr<FJsonValue>>* Actions = nullptr;
	const TSharedPtr<FJsonObject>* Object = nullptr;
	if (Field->TryGetArray(Actions))
	{
		RunActions(*Actions, Spell, Context);
	}
	else if (Field->TryGetObject(Object) && (*Object)->TryGetArrayField(TEXT("do"), Actions))
	{
		RunActions(*Actions, Spell, Context);
	}
}

void SpellInterpreter::RunActions(const TArray<TSharedPtr<FJsonValue>>& Actions, const TSharedPtr<FJsonObject>& Spell, const FSpellContext& Context)
{
	for (const TSharedPtr<FJsonValue>& ActionValue : Actions)
	{
		const TSharedPtr<FJsonObject>& Action = ActionValue->AsObject();
		if (Action->HasField(TEXT("effect")))
		{
			ApplyEffect(Action, Spell, Context);
		}
		else if (const TSharedPtr<FJsonObject> SpawnedBody = ObjectOrNull(Action, TEXT("spawn")))
		{
			// decision 7: a spawned body has the cast spell's name and style
			const TSharedPtr<FJsonObject> SubSpell = MakeShared<FJsonObject>();
			SubSpell->SetStringField(TEXT("name"), StringOr(Spell, TEXT("name"), TEXT("")));
			if (const TSharedPtr<FJsonObject> Style = ObjectOrNull(Spell, TEXT("style")))
			{
				SubSpell->SetObjectField(TEXT("style"), Style);
			}
			SubSpell->SetObjectField(TEXT("body"), SpawnedBody);
			CreateBody(SubSpell, Context);
		}
		else if (const TSharedPtr<FJsonObject> Motion = ObjectOrNull(Action, TEXT("set_motion")))
		{
			if (ASpellProjectile* Projectile = Cast<ASpellProjectile>(Context.ThisActor))
			{
				Projectile->SetMotion(Motion, Context);
			}
			else
			{
				NotImplemented(TEXT("set_motion on bodies other than projectiles"));
			}
		}
	}
}

TArray<AActor*> SpellInterpreter::FindTargets(const TSharedPtr<FJsonObject>& Selector, const FSpellContext& Context)
{
	return SelectTargets(Selector, Context);
}

bool SpellInterpreter::PassesFilter(const AActor* Actor, const TSharedPtr<FJsonObject>& Filter, const FSpellContext& Context)
{
	return FilterAllows(Actor, Filter, Context);
}

AActor* SpellInterpreter::NearestEntity(const FSpellContext& Context, const FVector& Center, double RangeMetres, const TSharedPtr<FJsonObject>& Filter)
{
	// DECISION: never the caster: a spell cast at the caster would find them at once
	AActor* Best = nullptr;
	double BestDistance = TNumericLimits<double>::Max();
	for (AActor* Entity : EntitiesAround(Context.World, Center, ToCm(RangeMetres)))
	{
		if (!IsValid(Entity) || Entity == Context.Caster || Entity == Context.ThisActor || !FilterAllows(Entity, Filter, Context))
		{
			continue;
		}
		const double Distance = FVector::DistSquared(Entity->GetActorLocation(), Center);
		if (Distance < BestDistance)
		{
			Best = Entity;
			BestDistance = Distance;
		}
	}
	return Best;
}

TArray<AActor*> SpellInterpreter::EntitiesNear(UWorld* World, const FVector& Center, double Radius)
{
	return EntitiesAround(World, Center, Radius);
}

TArray<AActor*> SpellInterpreter::OccupantsOf(UWorld* World, const TSharedPtr<FJsonObject>& Shape, const FVector& Location, const FVector& Facing)
{
	TArray<AActor*> Occupants;
	for (AActor* Entity : EntitiesAround(World, Location, ShapeReach(Shape)))
	{
		if (IsInsideShape(Shape, Entity, Location, Facing))
		{
			Occupants.Add(Entity);
		}
	}
	return Occupants;
}

double SpellInterpreter::ReachOf(const TSharedPtr<FJsonObject>& Shape)
{
	return ShapeReach(Shape);
}

FVector SpellInterpreter::BarrierExtentOf(const TSharedPtr<FJsonObject>& Shape)
{
	// DECISION: barriers block with a box, whatever their shape: flat shapes are 20 cm thick
	constexpr double FlatHalf = 10.0;
	const FString Kind = StringOr(Shape, TEXT("kind"), TEXT(""));
	const double Reach = ShapeReach(Shape);
	if (Kind == TEXT("box"))
	{
		return 0.5 * ToCm(1.0) * FVector(NumberOr(Shape, TEXT("depth"), 1.0), NumberOr(Shape, TEXT("width"), 1.0), NumberOr(Shape, TEXT("height"), 1.0));
	}
	if (Kind == TEXT("disc") || Kind == TEXT("ring"))
	{
		return FVector(FlatHalf, Reach, Reach);
	}
	if (Kind == TEXT("line"))
	{
		const double HalfWidth = ToCm(NumberOr(Shape, TEXT("width"), 1.0)) * 0.5;
		return FVector(Reach * 0.5, HalfWidth, HalfWidth);
	}
	return FVector(Reach);
}

void SpellInterpreter::DrawZone(UWorld* World, const TSharedPtr<FJsonObject>& Shape, const FVector& Location, const FVector& Facing, const FColor& Color, float Seconds)
{
	DrawShape(World, Shape, Location, Facing, Color, Seconds);
}

FVector SpellInterpreter::PlacementOf(const TSharedPtr<FJsonObject>& At, const FSpellContext& Context)
{
	return ResolvePlacement(At, Context);
}

FVector SpellInterpreter::CasterFacing(AActor* Caster)
{
	FVector ViewLocation, ViewDirection;
	GetCasterView(Caster, ViewLocation, ViewDirection);
	return ViewDirection.GetSafeNormal2D(UE_SMALL_NUMBER, Caster->GetActorForwardVector());
}

void SpellInterpreter::AddLight(AActor* Body, const TSharedPtr<FJsonObject>& Spell)
{
	const TSharedPtr<FJsonObject> BodyJson = BodyOf(Spell);
	const TSharedPtr<FJsonObject> Light = BodyJson ? ObjectOrNull(BodyJson, TEXT("light")) : nullptr;
	if (!Light)
	{
		return;
	}
	// DECISION: first guesses for what low, medium and high mean
	const FString Intensity = StringOr(Light, TEXT("intensity"), TEXT("medium"));
	UPointLightComponent* Component = NewObject<UPointLightComponent>(Body);
	Component->SetMobility(EComponentMobility::Movable);
	Component->SetupAttachment(Body->GetRootComponent());
	Component->RegisterComponent();
	Component->SetLightColor(FColor::FromHex(StringOr(Light, TEXT("color"), TEXT("#FFFFFF"))));
	Component->SetIntensity(Intensity == TEXT("high") ? 30000.f : Intensity == TEXT("low") ? 2000.f : 8000.f);
	Component->SetAttenuationRadius(static_cast<float>(ToCm(NumberOr(Light, TEXT("radius"), 1.0))));
}

FColor SpellInterpreter::SpellColor(const TSharedPtr<FJsonObject>& Spell)
{
	const TSharedPtr<FJsonObject> Style = ObjectOrNull(Spell, TEXT("style"));
	if (!Style)
	{
		return FColor::White;
	}
	FString Hex;
	if (Style->TryGetStringField(TEXT("color"), Hex))
	{
		return FColor::FromHex(Hex);
	}
	const FString Element = StringOr(Style, TEXT("element"), TEXT("neutral"));
	if (Element == TEXT("fire"))
	{
		return FColor::Orange;
	}
	if (Element == TEXT("ice") || Element == TEXT("water"))
	{
		return FColor::Cyan;
	}
	if (Element == TEXT("lightning") || Element == TEXT("light"))
	{
		return FColor::Yellow;
	}
	if (Element == TEXT("arcane"))
	{
		return FColor::Purple;
	}
	// v0.3 elements; DECISION: colors only, no interaction rules yet
	if (Element == TEXT("dark"))
	{
		return FColor(90, 30, 140);
	}
	if (Element == TEXT("earth"))
	{
		return FColor(150, 100, 50);
	}
	if (Element == TEXT("poison"))
	{
		return FColor(120, 220, 40);
	}
	if (Element == TEXT("wind"))
	{
		return FColor(200, 235, 255);
	}
	return FColor::White;
}

FString SpellInterpreter::LookOf(const TSharedPtr<FJsonObject>& Spell)
{
	const TSharedPtr<FJsonObject> Body = BodyOf(Spell);
	return Body ? StringOr(Body, TEXT("look"), TEXT("")) : FString();
}

void SpellInterpreter::DrawLook(UWorld* World, const FString& Look, const FVector& Location, const FVector& Facing, double Size, const FColor& Color, float Seconds)
{
	const FVector Forward = Facing.GetSafeNormal(UE_SMALL_NUMBER, FVector::ForwardVector);
	const FVector Right = FVector::CrossProduct(FVector::UpVector, Forward).GetSafeNormal(UE_SMALL_NUMBER, FVector::RightVector);
	const FVector Up = FVector::CrossProduct(Forward, Right);
	const float S = static_cast<float>(Size);

	if (Look == TEXT("ring") || Look == TEXT("portal"))
	{
		// upright, facing where it goes
		DrawDebugCircle(World, Location, S, 32, Color, false, Seconds, 0, 3.f, Right, Up, false);
		if (Look == TEXT("portal"))
		{
			DrawDebugCircle(World, Location, S * 0.7f, 32, Color, false, Seconds, 0, 1.f, Right, Up, false);
		}
	}
	else if (Look == TEXT("spear") || Look == TEXT("shard") || Look == TEXT("string"))
	{
		const double Length = Look == TEXT("shard") ? Size * 2.0 : Size * 5.0;
		DrawDebugDirectionalArrow(World, Location - Forward * Length * 0.5, Location + Forward * Length * 0.5, S, Color, false, Seconds, 0, Look == TEXT("string") ? 1.f : 3.f);
	}
	else if (Look == TEXT("blade"))
	{
		DrawDebugBox(World, Location, FVector(Size * 2.0, Size * 0.2, Size), FRotationMatrix::MakeFromXY(Forward, Right).ToQuat(), Color, false, Seconds, 0, 2.f);
	}
	else if (Look == TEXT("rock"))
	{
		DrawDebugSolidBox(World, Location, FVector(Size * 0.8), FRotationMatrix::MakeFromX(Forward).ToQuat(), Color, false, Seconds);
	}
	else if (Look == TEXT("beam"))
	{
		DrawDebugCylinder(World, Location, Location + Forward * Size * 8.0, S * 0.5f, 12, Color, false, Seconds, 0, 2.f);
	}
	else if (Look == TEXT("column"))
	{
		DrawDebugCylinder(World, Location, Location + FVector::UpVector * Size * 6.0, S, 16, Color, false, Seconds, 0, 2.f);
	}
	else if (Look == TEXT("cloud"))
	{
		for (int32 Index = 0; Index < 5; ++Index)
		{
			const double Angle = UE_DOUBLE_TWO_PI * Index / 5.0;
			const FVector Puff = Location + (Forward * FMath::Cos(Angle) + Right * FMath::Sin(Angle)) * Size * 0.6;
			DrawDebugSphere(World, Puff, S * 0.5f, 10, Color, false, Seconds, 0, 1.f);
		}
	}
	else
	{
		// sphere, bubble, or no look
		DrawDebugSphere(World, Location, Look == TEXT("bubble") ? S * 1.5f : S, Look == TEXT("bubble") ? 20 : 12, Color, false, Seconds, 0, Look == TEXT("bubble") ? 1.f : 2.f);
	}
}

void SpellInterpreter::Report(const FString& Message, const FColor& Color)
{
	// a fast `every` trigger would flood the screen with the same line
	static TMap<FString, double> LastShown;
	const double Now = FPlatformTime::Seconds();
	if (const double* Last = LastShown.Find(Message); Last && Now - *Last < 1.0)
	{
		return;
	}
	LastShown.Add(Message, Now);

	UE_LOG(LogAbilityLab, Display, TEXT("[Spell] %s"), *Message);
	if (GEngine)
	{
		GEngine->AddOnScreenDebugMessage(-1, 5.f, Color, Message);
	}
}
