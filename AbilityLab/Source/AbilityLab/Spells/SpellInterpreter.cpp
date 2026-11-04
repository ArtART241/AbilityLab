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
#include "SpellProjectile.h"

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

	/** `at`: anchor plus optional offset, resolved in the context the spell is created in (spec §4.3). */
	FVector ResolvePlacement(const TSharedPtr<FJsonObject>& At, const FSpellContext& Context)
	{
		FVector ViewLocation, ViewDirection;
		GetCasterView(Context.Caster, ViewLocation, ViewDirection);

		const FString Anchor = At ? StringOr(At, TEXT("anchor"), TEXT("caster")) : TEXT("caster");
		FVector Location = Context.Caster->GetActorLocation();
		FVector Facing = Context.Caster->GetActorForwardVector();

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
		else if (Anchor == TEXT("subject") && Context.Subject)
		{
			Location = Context.Subject->GetActorLocation();
			Facing = Context.Subject->GetActorForwardVector();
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

	bool PassesFilter(const AActor* Actor, const TSharedPtr<FJsonObject>& Filter, const FSpellContext& Context)
	{
		if (!Filter)
		{
			return true;
		}
		const bool bMissesRequiredTag = ListContainsAny(Filter, TEXT("tags_all"),
			[Actor](const FString& Tag) { return !Actor->ActorHasTag(FName(*Tag)); });
		if (bMissesRequiredTag)
		{
			return false;
		}
		if (Filter->HasField(TEXT("tags_any")))
		{
			const bool bHasAnyTag = ListContainsAny(Filter, TEXT("tags_any"),
				[Actor](const FString& Tag) { return Actor->ActorHasTag(FName(*Tag)); });
			if (!bHasAnyTag)
			{
				return false;
			}
		}
		if (Filter->HasField(TEXT("states_any")))
		{
			NotImplemented(TEXT("filter states_any (no states yet), ignoring it"));
		}
		bool bExcludeCaster = false;
		Filter->TryGetBoolField(TEXT("exclude_caster"), bExcludeCaster);
		return !(bExcludeCaster && Actor == Context.Caster);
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
		else if (Select == TEXT("this") && Context.ThisActor)
		{
			Candidates.Add(Context.ThisActor);
		}
		else if (Select == TEXT("nearest"))
		{
			NotImplemented(TEXT("selector nearest"));
		}

		const TSharedPtr<FJsonObject> Filter = ObjectOrNull(Selector, TEXT("filter"));
		return Candidates.FilterByPredicate([&](const AActor* Actor) { return IsValid(Actor) && PassesFilter(Actor, Filter, Context); });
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
		const double Amount = NumberOr(Effect, TEXT("amount"), 0.0) * FalloffAt(Target, Context);
		const TSharedPtr<FJsonObject> Style = ObjectOrNull(Spell, TEXT("style"));
		const FString Element = StringOr(Effect, TEXT("element"), Style ? StringOr(Style, TEXT("element"), TEXT("neutral")) : TEXT("neutral"));

		if (ICombatDamageable* Damageable = Cast<ICombatDamageable>(Target))
		{
			Damageable->ApplyDamage(Amount, Context.Caster, Target->GetActorLocation(), FVector::ZeroVector);
		}
		SpellInterpreter::Report(FString::Printf(TEXT("damage %.0f (%s) -> %s"), Amount, *Element, *Target->GetActorNameOrLabel()), FColor::Red);
		DrawDebugString(Context.World, Target->GetActorLocation() + FVector::UpVector * 100.0, FString::Printf(TEXT("-%.0f"), Amount), nullptr, FColor::Red, 1.5f);
	}

	void ApplyImpulse(const TSharedPtr<FJsonObject>& Effect, AActor* Target, const FSpellContext& Context)
	{
		const FString DirectionName = StringOr(Effect, TEXT("direction"), TEXT("view"));
		const FVector Direction = ResolveDirection(DirectionName, Target->GetActorLocation(), Context);
		// DECISION: strength is a velocity change in m/s, so heavy and light objects fly the same;
		// the mass limit (spec §5.4) comes later.
		const FVector Velocity = Direction * ToCm(NumberOr(Effect, TEXT("strength"), 0.0) * FalloffAt(Target, Context));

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
		DrawDebugDirectionalArrow(Context.World, Target->GetActorLocation(), Target->GetActorLocation() + Velocity * 0.2, 40.f, FColor::Cyan, false, 1.5f, 0, 3.f);
	}

	void ApplyEffect(const TSharedPtr<FJsonObject>& Effect, const TSharedPtr<FJsonObject>& Spell, const FSpellContext& Context)
	{
		const FString Name = StringOr(Effect, TEXT("effect"), TEXT(""));
		const TSharedPtr<FJsonObject> Selector = ObjectOrNull(Effect, TEXT("target"));
		if (!Selector)
		{
			return;
		}
		const TArray<AActor*> Targets = SelectTargets(Selector, Context);
		if (Targets.IsEmpty())
		{
			SpellInterpreter::Report(FString::Printf(TEXT("%s: no valid target"), *Name), FColor::Silver);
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
				Target->Destroy();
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
		if (Name == TEXT("view"))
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
		SpellInterpreter::RunTriggers(Spell, TEXT("start"), Context);

		const FVector Start = Context.ThisLocation;
		const FVector End = Start + Context.ThisFacing * ToCm(NumberOr(Body, TEXT("range"), 1.0));
		const FColor Color = SpellInterpreter::SpellColor(Spell);

		FHitResult Hit;
		FCollisionQueryParams Params(TEXT("SpellRay"), false, Parent.Caster);
		const bool bHit = Parent.World->LineTraceSingleByChannel(Hit, Start, End, ECC_Visibility, Params);
		DrawDebugLine(Parent.World, Start, bHit ? Hit.Location : End, Color, false, 1.5f, 0, 2.f);
		if (bHit)
		{
			DrawDebugPoint(Parent.World, Hit.Location, 16.f, Color, false, 1.5f);
			Context.Subject = Hit.GetActor();
			SpellInterpreter::RunTriggers(Spell, TEXT("hit"), Context);
		}
		else
		{
			SpellInterpreter::Report(TEXT("ray hit nothing"), FColor::Silver);
		}
	}

	void CreateProjectile(const TSharedPtr<FJsonObject>& Spell, const TSharedPtr<FJsonObject>& Body, const FSpellContext& Parent)
	{
		if (NumberOr(Body, TEXT("count"), 1.0) > 1.0)
		{
			NotImplemented(TEXT("projectile count > 1, spawning one"));
		}
		if (Body->HasField(TEXT("motion")) || Body->HasField(TEXT("modifiers")))
		{
			NotImplemented(TEXT("projectile motion and modifiers, flying straight"));
		}

		const FVector Origin = ResolvePlacement(ObjectOrNull(Body, TEXT("at")), Parent);
		const FVector Direction = BodyDirection(Body, Origin, Parent);

		FActorSpawnParameters Params;
		Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
		ASpellProjectile* Projectile = Parent.World->SpawnActor<ASpellProjectile>(Origin, Direction.Rotation(), Params);
		if (Projectile)
		{
			Projectile->Launch(Spell, Parent.Caster, Direction * ToCm(NumberOr(Body, TEXT("speed"), 1.0)),
				ToCm(NumberOr(Body, TEXT("max_range"), 100.0)),
				NumberOr(Body, TEXT("lifetime"), 0.0),
				NumberOr(Body, TEXT("gravity"), 0.0));
		}
	}

	void CreateZone(const TSharedPtr<FJsonObject>& Spell, const TSharedPtr<FJsonObject>& Body, const FSpellContext& Parent)
	{
		const TSharedPtr<FJsonObject> Shape = ObjectOrNull(Body, TEXT("shape"));
		if (!Shape || StringOr(Shape, TEXT("kind"), TEXT("")) != TEXT("sphere"))
		{
			NotImplemented(TEXT("zone shapes other than sphere"));
			return;
		}
		if (NumberOr(Body, TEXT("duration"), 0.0) > 0.0)
		{
			NotImplemented(TEXT("zones with duration, firing start once"));
		}

		const double Radius = ToCm(NumberOr(Shape, TEXT("radius"), 1.0));

		FSpellContext Context;
		Context.World = Parent.World;
		Context.Caster = Parent.Caster;
		Context.ThisLocation = ResolvePlacement(ObjectOrNull(Body, TEXT("at")), Parent);
		Context.ThisFacing = Parent.ThisFacing;
		Context.FalloffRadius = StringOr(Body, TEXT("falloff"), TEXT("none")) == TEXT("linear") ? Radius : 0.0;

		FCollisionObjectQueryParams ObjectTypes;
		ObjectTypes.AddObjectTypesToQuery(ECC_Pawn);
		ObjectTypes.AddObjectTypesToQuery(ECC_PhysicsBody);
		ObjectTypes.AddObjectTypesToQuery(ECC_WorldDynamic);

		TArray<FOverlapResult> Overlaps;
		Parent.World->OverlapMultiByObjectType(Overlaps, Context.ThisLocation, FQuat::Identity, ObjectTypes, FCollisionShape::MakeSphere(Radius));
		for (const FOverlapResult& Overlap : Overlaps)
		{
			if (AActor* Actor = Overlap.GetActor())
			{
				if (Actor->IsA<APawn>() || !Actor->Tags.IsEmpty()) {
					Context.Occupants.AddUnique(Actor);
				}
			}
		}

		DrawDebugSphere(Parent.World, Context.ThisLocation, static_cast<float>(Radius), 24, SpellInterpreter::SpellColor(Spell), false, 1.5f, 0, 2.f);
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
		else if (Type == TEXT("zone"))
		{
			CreateZone(Spell, Body, Parent);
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
		TEXT("Casts a spell from data/fixtures/valid, e.g. Spell.Cast bombarda"),
		FConsoleCommandWithWorldAndArgsDelegate::CreateStatic(&CastCommand));
}

TSharedPtr<FJsonObject> SpellInterpreter::LoadFixture(const FString& Name)
{
	const FString Path = FPaths::ConvertRelativePathToFull(
		FPaths::Combine(FPaths::ProjectDir(), TEXT("../data/fixtures/valid"), Name + TEXT(".json")));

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
	Context.ThisFacing = Caster->GetActorForwardVector();
	CreateBody(Spell, Context);
}

void SpellInterpreter::CastFixture(const FString& Name, AActor* Caster)
{
	if (const TSharedPtr<FJsonObject> Spell = LoadFixture(Name))
	{
		Report(FString::Printf(TEXT("cast %s"), *StringOr(Spell, TEXT("name"), Name)), SpellColor(Spell));
		CastSpell(Spell, Caster);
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

void SpellInterpreter::RunTriggers(const TSharedPtr<FJsonObject>& Spell, const FString& Event, const FSpellContext& Context)
{
	const TArray<TSharedPtr<FJsonValue>>* Triggers = nullptr;
	if (!Spell->TryGetArrayField(TEXT("triggers"), Triggers))
	{
		return;
	}
	for (const TSharedPtr<FJsonValue>& TriggerValue : *Triggers)
	{
		const TSharedPtr<FJsonObject>& Trigger = TriggerValue->AsObject();
		const TSharedPtr<FJsonObject> On = ObjectOrNull(Trigger, TEXT("on"));
		if (!On || StringOr(On, TEXT("event"), TEXT("")) != Event)
		{
			continue;
		}
		const TArray<TSharedPtr<FJsonValue>>* Actions = nullptr;
		if (!Trigger->TryGetArrayField(TEXT("actions"), Actions))
		{
			continue;
		}
		for (const TSharedPtr<FJsonValue>& ActionValue : *Actions)
		{
			const TSharedPtr<FJsonObject>& Action = ActionValue->AsObject();
			if (Action->HasField(TEXT("effect")))
			{
				ApplyEffect(Action, Spell, Context);
			}
			else if (const TSharedPtr<FJsonObject> SpawnAction = ObjectOrNull(Action, TEXT("spawn")))
			{
				if (const TSharedPtr<FJsonObject> SubSpell = ObjectOrNull(SpawnAction, TEXT("spell")))
				{
					CreateBody(SubSpell, Context);
				}
			}
			else
			{
				NotImplemented(TEXT("action set_motion"));
			}
		}
	}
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
	return FColor::White;
}

void SpellInterpreter::Report(const FString& Message, const FColor& Color)
{
	UE_LOG(LogAbilityLab, Display, TEXT("[Spell] %s"), *Message);
	if (GEngine)
	{
		GEngine->AddOnScreenDebugMessage(-1, 5.f, Color, Message);
	}
}
