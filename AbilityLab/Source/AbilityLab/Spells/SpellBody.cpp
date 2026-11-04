#include "SpellBody.h"

#include "Components/BoxComponent.h"
#include "DrawDebugHelpers.h"
#include "Dom/JsonObject.h"
#include "Engine/World.h"

TArray<TWeakObjectPtr<USpellTriggerComponent>> USpellTriggerComponent::LiveComponents;

namespace
{
	const TArray<TSharedPtr<FJsonValue>>* TriggersOf(const TSharedPtr<FJsonObject>& Spell)
	{
		const TArray<TSharedPtr<FJsonValue>>* Triggers = nullptr;
		return Spell && Spell->TryGetArrayField(TEXT("triggers"), Triggers) ? Triggers : nullptr;
	}

	TSharedPtr<FJsonObject> OnOf(const TSharedPtr<FJsonValue>& Trigger)
	{
		const TSharedPtr<FJsonObject>* On = nullptr;
		return Trigger->AsObject()->TryGetObjectField(TEXT("on"), On) ? *On : nullptr;
	}

	FString EventOf(const TSharedPtr<FJsonObject>& On)
	{
		FString Event;
		if (On)
		{
			On->TryGetStringField(TEXT("event"), Event);
		}
		return Event;
	}

	double NumberIn(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field, double Default)
	{
		double Value = Default;
		Object->TryGetNumberField(Field, Value);
		return Value;
	}
}

// --- triggers -------------------------------------------------------------------------

USpellTriggerComponent::USpellTriggerComponent()
{
	PrimaryComponentTick.bCanEverTick = true;
}

void USpellTriggerComponent::Setup(const TSharedPtr<FJsonObject>& InSpell, AActor* InCaster, const TSharedPtr<FJsonObject>& InShape, double InFalloffRadius, double InLifetime)
{
	Spell = InSpell;
	Caster = InCaster;
	Shape = InShape;
	FalloffRadius = InFalloffRadius;
	Lifetime = InLifetime;
	LiveComponents.Add(this);

	if (const TArray<TSharedPtr<FJsonValue>>* Triggers = TriggersOf(Spell))
	{
		for (const TSharedPtr<FJsonValue>& Trigger : *Triggers)
		{
			const TSharedPtr<FJsonObject> On = OnOf(Trigger);
			const FString Event = EventOf(On);
			double First = -1.0;
			if (Event == TEXT("after"))
			{
				First = NumberIn(On, TEXT("time"), 0.0);
			}
			else if (Event == TEXT("every"))
			{
				First = NumberIn(On, TEXT("interval"), 1.0);
			}
			else if (Event == TEXT("target_in_range"))
			{
				First = 0.0;
			}
			NextFire.Add(First);
		}
	}
}

FSpellContext USpellTriggerComponent::MakeContext(AActor* Subject) const
{
	const AActor* Owner = GetOwner();
	FSpellContext Context;
	Context.World = GetWorld();
	Context.Caster = Caster;
	Context.ThisActor = GetOwner();
	Context.ThisLocation = Owner->GetActorLocation();
	Context.ThisFacing = Owner->GetActorForwardVector();
	Context.Subject = Subject;
	Context.FalloffRadius = FalloffRadius;
	if (Shape)
	{
		Context.Occupants = SpellInterpreter::OccupantsOf(GetWorld(), Shape, Context.ThisLocation, Context.ThisFacing);
	}
	return Context;
}

void USpellTriggerComponent::FireTrigger(const TSharedPtr<FJsonValue>& Trigger, AActor* Subject)
{
	SpellInterpreter::RunTrigger(Trigger->AsObject(), Spell, MakeContext(Subject));
}

void USpellTriggerComponent::Fire(const FString& Event, AActor* Subject)
{
	if (const TArray<TSharedPtr<FJsonValue>>* Triggers = TriggersOf(Spell))
	{
		for (const TSharedPtr<FJsonValue>& Trigger : *Triggers)
		{
			if (EventOf(OnOf(Trigger)) == Event)
			{
				FireTrigger(Trigger, Subject);
			}
		}
	}
}

bool USpellTriggerComponent::IsOwnerGone() const
{
	return !IsValid(GetOwner()) || GetOwner()->IsActorBeingDestroyed() || !IsValid(Caster);
}

void USpellTriggerComponent::TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction)
{
	Super::TickComponent(DeltaTime, TickType, ThisTickFunction);
	if (IsOwnerGone())
	{
		return;
	}
	Elapsed += DeltaTime;

	const TArray<TSharedPtr<FJsonValue>>* Triggers = TriggersOf(Spell);
	const int32 NumTriggers = Triggers ? Triggers->Num() : 0;
	for (int32 Index = 0; Index < NumTriggers && !IsOwnerGone(); ++Index)
	{
		const TSharedPtr<FJsonValue>& Trigger = (*Triggers)[Index];
		const TSharedPtr<FJsonObject> On = OnOf(Trigger);
		const FString Event = EventOf(On);

		if (Event == TEXT("after") && NextFire[Index] >= 0.0 && Elapsed >= NextFire[Index])
		{
			NextFire[Index] = -1.0;
			FireTrigger(Trigger, nullptr);
		}
		else if (Event == TEXT("every") && Elapsed >= NextFire[Index])
		{
			NextFire[Index] += NumberIn(On, TEXT("interval"), 1.0);
			FireTrigger(Trigger, nullptr);
		}
		else if (Event == TEXT("target_in_range") && NextFire[Index] >= 0.0)
		{
			// DECISION: fires once per body, on the first target found
			const TArray<AActor*> Found = SpellInterpreter::FindInRange(On, MakeContext(nullptr));
			if (!Found.IsEmpty())
			{
				NextFire[Index] = -1.0;
				FireTrigger(Trigger, Found[0]);
			}
		}
		else if (Event == TEXT("enter") && Shape)
		{
			const FSpellContext Context = MakeContext(nullptr);
			for (AActor* Occupant : Context.Occupants)
			{
				bool bAlreadyInside = false;
				Inside.Add(TWeakObjectPtr<AActor>(Occupant), &bAlreadyInside);
				if (!bAlreadyInside && !IsOwnerGone())
				{
					FireTrigger(Trigger, Occupant);
				}
			}
		}
	}

	if (Lifetime > 0.0 && Elapsed >= Lifetime && !IsOwnerGone())
	{
		Fire(TEXT("expire"));
		GetOwner()->Destroy();
	}
}

bool USpellTriggerComponent::TryRecast(const FString& SpellName, const AActor* InCaster)
{
	for (const TWeakObjectPtr<USpellTriggerComponent>& Weak : LiveComponents)
	{
		USpellTriggerComponent* Component = Weak.Get();
		if (!Component || Component->Caster != InCaster || Component->IsOwnerGone())
		{
			continue;
		}
		FString Name;
		Component->Spell->TryGetStringField(TEXT("name"), Name);
		const TArray<TSharedPtr<FJsonValue>>* Triggers = TriggersOf(Component->Spell);
		const bool bHasRecast = Triggers && Triggers->ContainsByPredicate([](const TSharedPtr<FJsonValue>& Trigger)
		{
			return EventOf(OnOf(Trigger)) == TEXT("recast");
		});
		if (Name == SpellName && bHasRecast)
		{
			SpellInterpreter::Report(FString::Printf(TEXT("recast %s"), *Name));
			Component->Fire(TEXT("recast"));
			// DECISION: a recast uses the body up
			Component->GetOwner()->Destroy();
			return true;
		}
	}
	return false;
}

void USpellTriggerComponent::EndPlay(const EEndPlayReason::Type EndPlayReason)
{
	LiveComponents.RemoveAll([this](const TWeakObjectPtr<USpellTriggerComponent>& Weak)
	{
		return !Weak.IsValid() || Weak.Get() == this;
	});
	Super::EndPlay(EndPlayReason);
}

// --- lasting bodies -----------------------------------------------------------------

ASpellBody::ASpellBody()
{
	PrimaryActorTick.bCanEverTick = true;

	Root = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	Root->SetMobility(EComponentMobility::Movable);
	RootComponent = Root;

	Blocker = CreateDefaultSubobject<UBoxComponent>(TEXT("Blocker"));
	Blocker->SetupAttachment(Root);
	Blocker->SetCollisionEnabled(ECollisionEnabled::NoCollision);
}

void ASpellBody::Setup(const TSharedPtr<FJsonObject>& InSpell, const TSharedPtr<FJsonObject>& InBody, AActor* InCaster)
{
	Body = InBody;
	Caster = InCaster;
	Color = SpellInterpreter::SpellColor(InSpell);

	FString Type;
	Body->TryGetStringField(TEXT("type"), Type);

	const TSharedPtr<FJsonObject>* ShapeField = nullptr;
	if (Body->TryGetObjectField(TEXT("shape"), ShapeField))
	{
		Shape = *ShapeField;
	}

	double Lifespan = 0.0;
	double Falloff = 0.0;
	TSharedPtr<FJsonObject> ZoneShape;
	if (Type == TEXT("zone"))
	{
		Lifespan = NumberIn(Body, TEXT("duration"), 0.0);
		ZoneShape = Shape;
		FString FalloffKind;
		if (Body->TryGetStringField(TEXT("falloff"), FalloffKind) && FalloffKind == TEXT("linear"))
		{
			Falloff = SpellInterpreter::ReachOf(Shape);
		}
	}
	else
	{
		Lifespan = NumberIn(Body, TEXT("lifetime"), 0.0);
	}

	if (Type == TEXT("orb"))
	{
		FString Motion;
		bFollowsCaster = Body->TryGetStringField(TEXT("motion"), Motion) && Motion == TEXT("follow");
	}
	else if (Type == TEXT("barrier"))
	{
		Body->TryGetBoolField(TEXT("follows_caster"), bFollowsCaster);
		SetupBarrier();
	}

	SpellInterpreter::AddProperties(this, InSpell);

	Triggers = NewObject<USpellTriggerComponent>(this);
	Triggers->Setup(InSpell, Caster, ZoneShape, Falloff, Lifespan);
	Triggers->RegisterComponent();
	Triggers->Fire(TEXT("start"));
}

void ASpellBody::SetupBarrier()
{
	if (!Shape)
	{
		return;
	}
	Blocker->SetBoxExtent(SpellInterpreter::BarrierExtentOf(Shape));
	Blocker->SetCollisionObjectType(ECC_WorldDynamic);
	Blocker->SetCollisionResponseToAllChannels(ECR_Ignore);

	const TArray<TSharedPtr<FJsonValue>>* Blocks = nullptr;
	if (Body->TryGetArrayField(TEXT("blocks"), Blocks))
	{
		for (const TSharedPtr<FJsonValue>& Block : *Blocks)
		{
			const FString What = Block->AsString();
			if (What == TEXT("projectiles"))
			{
				// spell projectiles are WorldDynamic
				Blocker->SetCollisionResponseToChannel(ECC_WorldDynamic, ECR_Block);
			}
			else if (What == TEXT("creatures"))
			{
				Blocker->SetCollisionResponseToChannel(ECC_Pawn, ECR_Block);
			}
			else
			{
				SpellInterpreter::Report(FString::Printf(TEXT("not implemented yet: barrier blocking %s"), *What), FColor::Orange);
			}
		}
	}
	Blocker->SetCollisionEnabled(ECollisionEnabled::QueryAndPhysics);
}

void ASpellBody::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	if (bFollowsCaster && IsValid(Caster))
	{
		FSpellContext Context;
		Context.World = GetWorld();
		Context.Caster = Caster;
		const TSharedPtr<FJsonObject>* At = nullptr;
		Body->TryGetObjectField(TEXT("at"), At);
		SetActorLocationAndRotation(SpellInterpreter::PlacementOf(At ? *At : nullptr, Context), SpellInterpreter::CasterFacing(Caster).Rotation());
	}

	if (Blocker->IsCollisionEnabled())
	{
		DrawDebugBox(GetWorld(), Blocker->GetComponentLocation(), Blocker->GetScaledBoxExtent(), Blocker->GetComponentQuat(), Color, false, -1.f, 0, 2.f);
	}
	else if (Shape)
	{
		SpellInterpreter::DrawZone(GetWorld(), Shape, GetActorLocation(), GetActorForwardVector(), Color, -1.f);
	}
	else
	{
		DrawDebugSphere(GetWorld(), GetActorLocation(), 15.f, 12, Color, false, -1.f, 0, 2.f);
	}
}
