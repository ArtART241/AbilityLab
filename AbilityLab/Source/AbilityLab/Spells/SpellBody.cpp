#include "SpellBody.h"

#include "Components/BoxComponent.h"
#include "DrawDebugHelpers.h"
#include "Dom/JsonObject.h"
#include "Engine/World.h"
#include "SpellFx.h"

TArray<TWeakObjectPtr<USpellTriggerComponent>> USpellTriggerComponent::LiveComponents;

namespace
{
	double NumberIn(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field, double Default)
	{
		double Value = Default;
		Object->TryGetNumberField(Field, Value);
		return Value;
	}
}

// --- events -----------------------------------------------------------------------------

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

	if (const TSharedPtr<FJsonObject> After = EventObject(TEXT("after")))
	{
		NextAfter = NumberIn(After, TEXT("time"), 0.0);
	}
	if (const TSharedPtr<FJsonObject> Every = EventObject(TEXT("every")))
	{
		NextEvery = NumberIn(Every, TEXT("interval"), 1.0);
	}
	bNearPending = EventObject(TEXT("near")).IsValid();
}

TSharedPtr<FJsonObject> USpellTriggerComponent::EventObject(const FString& Event) const
{
	const TSharedPtr<FJsonValue> Field = SpellInterpreter::EventOf(Spell, Event);
	const TSharedPtr<FJsonObject>* Object = nullptr;
	return Field && Field->TryGetObject(Object) ? *Object : nullptr;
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

void USpellTriggerComponent::Fire(const FString& Event, AActor* Subject)
{
	SpellInterpreter::RunTriggers(Spell, Event, MakeContext(Subject));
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

	if (NextAfter >= 0.0 && Elapsed >= NextAfter)
	{
		NextAfter = -1.0;
		Fire(TEXT("after"));
	}
	if (NextEvery >= 0.0 && Elapsed >= NextEvery && !IsOwnerGone())
	{
		NextEvery += NumberIn(EventObject(TEXT("every")), TEXT("interval"), 1.0);
		Fire(TEXT("every"));
	}
	if (bNearPending && !IsOwnerGone())
	{
		// DECISION: fires once per body, on the nearest thing in range that passes the filter
		const TSharedPtr<FJsonObject> Near = EventObject(TEXT("near"));
		const TSharedPtr<FJsonObject>* Filter = nullptr;
		Near->TryGetObjectField(TEXT("filter"), Filter);
		if (AActor* Found = SpellInterpreter::NearestEntity(MakeContext(nullptr), GetOwner()->GetActorLocation(),
			NumberIn(Near, TEXT("range"), 1.0), Filter ? *Filter : nullptr))
		{
			bNearPending = false;
			Fire(TEXT("near"), Found);
		}
	}
	if (Shape && !IsOwnerGone())
	{
		if (const TSharedPtr<FJsonObject> Enter = EventObject(TEXT("enter")))
		{
			const TSharedPtr<FJsonObject>* Filter = nullptr;
			Enter->TryGetObjectField(TEXT("filter"), Filter);
			const FSpellContext Context = MakeContext(nullptr);
			for (AActor* Occupant : Context.Occupants)
			{
				bool bAlreadyInside = false;
				Inside.Add(TWeakObjectPtr<AActor>(Occupant), &bAlreadyInside);
				// v0.3: on_enter can react to some things only, as on_near can
				if (!bAlreadyInside && !IsOwnerGone() && SpellInterpreter::PassesFilter(Occupant, Filter ? *Filter : nullptr, Context))
				{
					Fire(TEXT("enter"), Occupant);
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
		if (Name == SpellName && SpellInterpreter::EventOf(Component->Spell, TEXT("recast")))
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

int32 USpellTriggerComponent::LiveBodiesOf(const AActor* InCaster)
{
	int32 Count = 0;
	for (const TWeakObjectPtr<USpellTriggerComponent>& Weak : LiveComponents)
	{
		const USpellTriggerComponent* Component = Weak.Get();
		if (Component && Component->Caster == InCaster && !Component->IsOwnerGone())
		{
			++Count;
		}
	}
	return Count;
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
	Spell = InSpell;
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

	// v0.3: orbs, barriers and zones can follow their anchor
	Body->TryGetBoolField(TEXT("follows_anchor"), bFollowsAnchor);
	const TSharedPtr<FJsonObject>* At = nullptr;
	FString Anchor;
	if (bFollowsAnchor && Body->TryGetObjectField(TEXT("at"), At) && (*At)->TryGetStringField(TEXT("anchor"), Anchor)
		&& Anchor != TEXT("caster") && Anchor != TEXT("wand_tip"))
	{
		// DECISION: `this` is where the parent was when it spawned this body, `nearest` what was
		// closest then, and `aim_point` where the caster aimed then (v0.3.1, item 5); none of them
		// is something to follow. Otherwise a wall "where I'm aiming" slides with the crosshair.
		bFollowsAnchor = false;
	}
	Look = SpellInterpreter::LookOf(InSpell);
	if (Type == TEXT("barrier"))
	{
		SetupBarrier();
	}
	if (Type == TEXT("zone") || Type == TEXT("barrier"))
	{
		SpellFx::AttachArea(this, Shape, InSpell, Type == TEXT("barrier"));
	}
	else
	{
		SpellFx::AttachOrb(this, InSpell);
	}

	SpellInterpreter::AddLight(this, InSpell);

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
				// spell projectiles are WorldDynamic, the enemies' attack shots PhysicsBody
				// (play test 08.11.: walls let every attack through before)
				Blocker->SetCollisionResponseToChannel(ECC_WorldDynamic, ECR_Block);
				Blocker->SetCollisionResponseToChannel(ECC_PhysicsBody, ECR_Block);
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

	if (bFollowsAnchor && IsValid(Caster))
	{
		FSpellContext Context;
		Context.World = GetWorld();
		Context.Caster = Caster;
		const TSharedPtr<FJsonObject>* At = nullptr;
		Body->TryGetObjectField(TEXT("at"), At);
		SetActorLocationAndRotation(SpellInterpreter::PlacementOf(At ? *At : nullptr, Context), SpellInterpreter::CasterFacing(Caster).Rotation());
	}

	if (!SpellFx::DebugDraw())
	{
		return;
	}
	if (Blocker->IsCollisionEnabled())
	{
		DrawDebugBox(GetWorld(), Blocker->GetComponentLocation(), Blocker->GetScaledBoxExtent(), Blocker->GetComponentQuat(), Color, false, -1.f, 0, 2.f);
	}
	else if (Shape)
	{
		SpellInterpreter::DrawZone(GetWorld(), Shape, GetActorLocation(), GetActorForwardVector(), Color, -1.f);
	}
	if (!Shape)
	{
		SpellInterpreter::DrawLook(GetWorld(), Look, GetActorLocation(), GetActorForwardVector(), 15.0, Color);
	}
	else if (!Look.IsEmpty())
	{
		// a zone or barrier keeps its shape; its look marks the middle
		SpellInterpreter::DrawLook(GetWorld(), Look, GetActorLocation(), GetActorForwardVector(), 50.0, Color);
	}
}
