#include "SpellFx.h"

#include "AbilityLab.h"
#include "Components/SkeletalMeshComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "HAL/IConsoleManager.h"
#include "Misc/Paths.h"
#include "NiagaraComponent.h"
#include "NiagaraFunctionLibrary.h"
#include "NiagaraSystem.h"
#include "SpellInterpreter.h"
#include "TimerManager.h"

namespace
{
	TAutoConsoleVariable<int32> CVarFx(TEXT("spell.Fx"), 1, TEXT("1: spells show Niagara effects, 0: they don't"));
	TAutoConsoleVariable<int32> CVarDebugDraw(TEXT("spell.DebugDraw"), 0, TEXT("1: spells also draw their debug shapes"));

	// The systems used, relative to /Game/NiagaraExamples. DECISION: chosen from the pack's
	// parameters (docs/findings/vfx-sources.md); first picks, to be tuned by looking at them.
	const TCHAR* Core = TEXT("FX_PickUp/NS_Pickup_Idle");
	const TCHAR* Sparks = TEXT("FX_Sparks/NS_Spark_Continuous");
	const TCHAR* SparkBurst = TEXT("FX_Sparks/NS_Spark_Burst");
	const TCHAR* Fire = TEXT("FX_Misc/NS_Fire");
	const TCHAR* SmokeTrail = TEXT("FX_Weapons/Trails/NS_RocketTrail");
	const TCHAR* SmokePlume = TEXT("FX_Smoke/NS_Smoke_Plume");
	const TCHAR* Bubbles = TEXT("FX_Misc/NS_Bubble_Burst");
	const TCHAR* ImpactStone = TEXT("FX_Weapons/Impacts/NS_Impact_Concrete");
	const TCHAR* ExplosionSmall = TEXT("FX_Explosions/NS_Explosion_Small");
	const TCHAR* ExplosionMedium = TEXT("FX_Explosions/NS_Explosion_Medium");
	const TCHAR* ExplosionLarge = TEXT("FX_Explosions/NS_Explosion");
	const TCHAR* DirtSmall = TEXT("FX_Explosions/NS_Dirt_Explosion_Small");
	const TCHAR* DirtMedium = TEXT("FX_Explosions/NS_Dirt_Explosion_Medium");
	const TCHAR* DirtLarge = TEXT("FX_Explosions/NS_Dirt_Explosion");
	const TCHAR* BoundarySphere = TEXT("FX_Misc/NS_Boundary_Sphere");
	const TCHAR* BoundaryBox = TEXT("FX_Misc/NS_Boundary_Box");
	const TCHAR* BoundaryCylinder = TEXT("FX_Misc/NS_Boundary_Cylinder");
	const TCHAR* Arc = TEXT("FX_Ribbons/NS_TeslaCoil");
	const TCHAR* Tracer = TEXT("FX_Weapons/Trails/NS_BulletTracer");
	const TCHAR* Pillar = TEXT("FX_Markers/NS_Marker_Location");
	const TCHAR* HealGlow = TEXT("FX_PickUp/NS_Pickup_Success");
	const TCHAR* Appear = TEXT("FX_PickUp/NS_Pickup_Spawn");
	const TCHAR* DebuffOnBody = TEXT("FX_Player/NS_Player_DeBuff_Looping");

	UNiagaraSystem* System(const TCHAR* Relative)
	{
		static TMap<FString, UNiagaraSystem*> Loaded;
		if (UNiagaraSystem** Found = Loaded.Find(Relative))
		{
			return *Found;
		}
		const FString Name = FPaths::GetBaseFilename(Relative);
		UNiagaraSystem* Loading = LoadObject<UNiagaraSystem>(nullptr, *FString::Printf(TEXT("/Game/NiagaraExamples/%s.%s"), Relative, *Name));
		if (Loading)
		{
			Loading->AddToRoot(); // loaded once, kept for the session
		}
		else
		{
			UE_LOG(LogAbilityLab, Warning, TEXT("[SpellFx] missing effect %s (Niagara Examples Pack not added?)"), Relative);
		}
		Loaded.Add(Relative, Loading);
		return Loading;
	}

	/** User parameters to set before the system starts, so its first frame already has them. */
	struct FParams
	{
		TArray<TPair<FName, FLinearColor>> Colors;
		TArray<TPair<FName, float>> Floats;
		TArray<TPair<FName, FVector>> Vectors;

		FParams& Color(const TCHAR* Name, const FLinearColor& Value) { Colors.Add(TPair<FName, FLinearColor>(FName(Name), Value)); return *this; }
		FParams& Float(const TCHAR* Name, double Value) { Floats.Add(TPair<FName, float>(FName(Name), static_cast<float>(Value))); return *this; }
		FParams& Vector(const TCHAR* Name, const FVector& Value) { Vectors.Add(TPair<FName, FVector>(FName(Name), Value)); return *this; }

		void ApplyTo(UNiagaraComponent* Component) const
		{
			for (const TPair<FName, FLinearColor>& Item : Colors)
			{
				Component->SetVariableLinearColor(Item.Key, Item.Value);
			}
			for (const TPair<FName, float>& Item : Floats)
			{
				Component->SetVariableFloat(Item.Key, Item.Value);
			}
			for (const TPair<FName, FVector>& Item : Vectors)
			{
				Component->SetVariableVec3(Item.Key, Item.Value);
			}
		}
	};

	UNiagaraComponent* SpawnAt(UWorld* World, const TCHAR* Which, const FVector& Location, const FRotator& Rotation, double Scale, const FParams& Params)
	{
		UNiagaraSystem* Template = World && CVarFx.GetValueOnGameThread() ? System(Which) : nullptr;
		if (!Template)
		{
			return nullptr;
		}
		UNiagaraComponent* Component = UNiagaraFunctionLibrary::SpawnSystemAtLocation(World, Template, Location, Rotation, FVector(Scale), true, false, ENCPoolMethod::AutoRelease);
		if (Component)
		{
			Params.ApplyTo(Component);
			Component->Activate(true);
		}
		return Component;
	}

	/** Follows the actor and ends with it. */
	UNiagaraComponent* SpawnOn(AActor* Actor, const TCHAR* Which, const FVector& Offset, double Scale, const FParams& Params)
	{
		UNiagaraSystem* Template = Actor && Actor->GetRootComponent() && CVarFx.GetValueOnGameThread() ? System(Which) : nullptr;
		if (!Template)
		{
			return nullptr;
		}
		UNiagaraComponent* Component = UNiagaraFunctionLibrary::SpawnSystemAttached(Template, Actor->GetRootComponent(), NAME_None, Offset, FRotator::ZeroRotator,
			EAttachLocation::KeepRelativeOffset, false, false);
		if (Component)
		{
			// the root may be scaled (a training target): keep the effect's own size
			Component->SetAbsolute(false, false, true);
			Component->SetWorldScale3D(FVector(Scale));
			Params.ApplyTo(Component);
			Component->Activate(true);
		}
		return Component;
	}

	/** Lets a looping system (boundaries, arcs) show for a moment only. */
	void StopAfter(UNiagaraComponent* Component, float Seconds)
	{
		if (!Component || !Component->GetWorld())
		{
			return;
		}
		FTimerHandle Timer;
		TWeakObjectPtr<UNiagaraComponent> Weak = Component;
		Component->GetWorld()->GetTimerManager().SetTimer(Timer, FTimerDelegate::CreateLambda([Weak]()
		{
			if (UNiagaraComponent* Alive = Weak.Get())
			{
				Alive->Deactivate();
			}
		}), Seconds, false);
	}

	FString ElementOf(const TSharedPtr<FJsonObject>& Spell)
	{
		const TSharedPtr<FJsonObject>* Style = nullptr;
		FString Element = TEXT("neutral");
		if (Spell && Spell->TryGetObjectField(TEXT("style"), Style))
		{
			(*Style)->TryGetStringField(TEXT("element"), Element);
		}
		return Element;
	}

	FLinearColor ColorOf(const TSharedPtr<FJsonObject>& Spell)
	{
		return FLinearColor(SpellInterpreter::SpellColor(Spell));
	}

	/** Brighter than the color itself, for what should glow. */
	FLinearColor GlowOf(const TSharedPtr<FJsonObject>& Spell)
	{
		return ColorOf(Spell) * 4.f;
	}

	double NumberIn(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field, double Default)
	{
		double Value = Default;
		if (Object)
		{
			Object->TryGetNumberField(Field, Value);
		}
		return Value;
	}

	FLinearColor StateColor(FName State)
	{
		const FString Name = State.ToString();
		if (Name == TEXT("frozen")) { return FLinearColor(0.4f, 0.8f, 2.f); }
		if (Name == TEXT("petrified")) { return FLinearColor(0.6f, 0.6f, 0.55f); }
		if (Name == TEXT("slowed")) { return FLinearColor(0.3f, 0.4f, 1.f); }
		if (Name == TEXT("asleep")) { return FLinearColor(0.8f, 0.4f, 1.5f); }
		if (Name == TEXT("wet")) { return FLinearColor(0.2f, 0.5f, 1.5f); }
		if (Name == TEXT("rooted")) { return FLinearColor(0.7f, 0.45f, 0.2f); }
		return FLinearColor(1.f, 1.f, 1.f);
	}
}

bool SpellFx::DebugDraw()
{
	return CVarDebugDraw.GetValueOnGameThread() != 0;
}

void SpellFx::AttachTravel(AActor* Body, const TSharedPtr<FJsonObject>& Spell, double SizeCm)
{
	const FString Element = ElementOf(Spell);
	const double Scale = FMath::Clamp(SizeCm / 40.0, 0.4, 4.0);
	SpawnOn(Body, Core, FVector::ZeroVector, Scale, FParams().Color(TEXT("Color"), GlowOf(Spell)).Color(TEXT("Color Secondary"), ColorOf(Spell)));

	if (Element == TEXT("fire"))
	{
		SpawnOn(Body, Fire, FVector::ZeroVector, 0.25 * Scale, FParams().Color(TEXT("Flame Color"), GlowOf(Spell)));
	}
	else if (Element == TEXT("earth") || Element == TEXT("poison") || Element == TEXT("wind") || Element == TEXT("dark"))
	{
		SpawnOn(Body, SmokeTrail, FVector::ZeroVector, Scale, FParams().Color(TEXT("Smoke Color"), ColorOf(Spell)).Float(TEXT("Flare Active"), 0.0));
	}
	else
	{
		SpawnOn(Body, Sparks, FVector::ZeroVector, Scale, FParams().Color(TEXT("Smoke Color"), ColorOf(Spell)).Float(TEXT("Size"), 0.5 * Scale));
	}
}

void SpellFx::Impact(UWorld* World, const FVector& Location, const TSharedPtr<FJsonObject>& Spell)
{
	const FString Element = ElementOf(Spell);
	if (Element == TEXT("earth"))
	{
		SpawnAt(World, ImpactStone, Location, FRotator::ZeroRotator, 1.0, FParams());
	}
	else if (Element == TEXT("water") || Element == TEXT("ice"))
	{
		SpawnAt(World, Bubbles, Location, FRotator::ZeroRotator, 1.0, FParams());
	}
	SpawnAt(World, SparkBurst, Location, FRotator::ZeroRotator, 1.0, FParams().Color(TEXT("Smoke Color"), ColorOf(Spell)).Float(TEXT("Size"), 0.6));
}

void SpellFx::Explosion(UWorld* World, const FVector& Location, double RadiusCm, const TSharedPtr<FJsonObject>& Spell)
{
	// a spell often has several effects on the same `area`: one explosion is enough
	static uint64 LastFrame = 0;
	static FVector LastLocation = FVector::ZeroVector;
	if (LastFrame == GFrameCounter && FVector::Dist(LastLocation, Location) < 50.0)
	{
		return;
	}
	LastFrame = GFrameCounter;
	LastLocation = Location;

	const bool bEarth = ElementOf(Spell) == TEXT("earth");
	const TCHAR* Which = RadiusCm <= 250.0 ? (bEarth ? DirtSmall : ExplosionSmall)
		: RadiusCm <= 600.0 ? (bEarth ? DirtMedium : ExplosionMedium)
		: (bEarth ? DirtLarge : ExplosionLarge);
	const double Base = RadiusCm <= 250.0 ? 200.0 : RadiusCm <= 600.0 ? 450.0 : 800.0;
	const FLinearColor Smoke = ElementOf(Spell) == TEXT("fire") ? FLinearColor(0.08f, 0.06f, 0.05f) : ColorOf(Spell) * 0.6f;
	SpawnAt(World, Which, Location, FRotator::ZeroRotator, FMath::Clamp(RadiusCm / Base, 0.5, 2.0),
		FParams().Color(TEXT("Smoke Color"), Smoke).Color(TEXT("Dirt Color"), ColorOf(Spell) * 0.3f));

	// the reach of the effect, as a flash of its boundary
	StopAfter(SpawnAt(World, BoundarySphere, Location, FRotator::ZeroRotator, 1.0,
		FParams().Color(TEXT("Color"), GlowOf(Spell)).Float(TEXT("Radius"), RadiusCm)), 0.4f);
}

void SpellFx::Burst(UWorld* World, const FVector& Location, const FVector& Facing, const TSharedPtr<FJsonObject>& Shape, const TSharedPtr<FJsonObject>& Spell)
{
	FString Kind;
	Shape->TryGetStringField(TEXT("kind"), Kind);
	if (Kind == TEXT("cone") || Kind == TEXT("line"))
	{
		// along the facing, so a breath of fire or a slash shows where it reached
		const double Length = NumberIn(Shape, TEXT("length"), 1.0) * 100.0;
		const int32 Steps = FMath::Clamp(static_cast<int32>(Length / 200.0), 2, 6);
		for (int32 Step = 1; Step <= Steps; ++Step)
		{
			const double Along = Length * Step / (Steps + 1);
			const double Spread = Kind == TEXT("cone") ? Along * FMath::Tan(FMath::DegreesToRadians(NumberIn(Shape, TEXT("angle"), 30.0) * 0.5)) : 50.0;
			if (ElementOf(Spell) == TEXT("fire"))
			{
				StopAfter(SpawnAt(World, Fire, Location + Facing * Along, FRotator::ZeroRotator, FMath::Clamp(Spread / 150.0, 0.3, 2.0),
					FParams().Color(TEXT("Flame Color"), GlowOf(Spell))), 0.6f);
			}
			SpawnAt(World, SparkBurst, Location + Facing * Along, Facing.Rotation(), FMath::Clamp(Spread / 100.0, 0.5, 3.0),
				FParams().Color(TEXT("Smoke Color"), ColorOf(Spell)));
		}
		return;
	}
	const double Radius = Kind == TEXT("box")
		? 50.0 * FMath::Max3(NumberIn(Shape, TEXT("width"), 1.0), NumberIn(Shape, TEXT("height"), 1.0), NumberIn(Shape, TEXT("depth"), 1.0))
		: Kind == TEXT("ring") ? (NumberIn(Shape, TEXT("inner"), 0.0) + NumberIn(Shape, TEXT("width"), 1.0)) * 100.0
		: NumberIn(Shape, TEXT("radius"), 1.0) * 100.0;
	Explosion(World, Location, Radius, Spell);
}

void SpellFx::AttachArea(AActor* Body, const TSharedPtr<FJsonObject>& Shape, const TSharedPtr<FJsonObject>& Spell, bool bBarrier)
{
	if (!Shape)
	{
		return;
	}
	FString Kind;
	Shape->TryGetStringField(TEXT("kind"), Kind);
	const FLinearColor Color = bBarrier ? GlowOf(Spell) * 1.5f : GlowOf(Spell);
	double Radius = NumberIn(Shape, TEXT("radius"), 1.0) * 100.0;

	if (Kind == TEXT("sphere"))
	{
		SpawnOn(Body, BoundarySphere, FVector::ZeroVector, 1.0, FParams().Color(TEXT("Color"), Color).Float(TEXT("Radius"), Radius));
	}
	else if (Kind == TEXT("disc") || Kind == TEXT("ring"))
	{
		if (Kind == TEXT("ring"))
		{
			Radius = (NumberIn(Shape, TEXT("inner"), 0.0) + NumberIn(Shape, TEXT("width"), 1.0)) * 100.0;
		}
		SpawnOn(Body, BoundaryCylinder, FVector::ZeroVector, 1.0, FParams().Color(TEXT("Color"), Color).Float(TEXT("Radius"), Radius).Float(TEXT("Height"), bBarrier ? Radius * 2.0 : 30.0));
	}
	else
	{
		// box, cone and line as a box: for a cone or line it starts at the body and reaches forward
		FVector Dimensions;
		FVector Offset = FVector::ZeroVector;
		if (Kind == TEXT("box"))
		{
			Dimensions = 100.0 * FVector(NumberIn(Shape, TEXT("depth"), 1.0), NumberIn(Shape, TEXT("width"), 1.0), NumberIn(Shape, TEXT("height"), 1.0));
		}
		else
		{
			const double Length = NumberIn(Shape, TEXT("length"), 1.0) * 100.0;
			const double Width = Kind == TEXT("cone") ? 2.0 * Length * FMath::Tan(FMath::DegreesToRadians(NumberIn(Shape, TEXT("angle"), 30.0) * 0.5)) : NumberIn(Shape, TEXT("width"), 1.0) * 100.0;
			Dimensions = FVector(Length, Width, FMath::Min(Width, 300.0));
			Offset = FVector(Length * 0.5, 0.0, 0.0);
		}
		Radius = Dimensions.GetMax() * 0.5;
		SpawnOn(Body, BoundaryBox, Offset, 1.0, FParams().Color(TEXT("Color"), Color).Vector(TEXT("Dimensions"), Dimensions));
	}

	if (bBarrier)
	{
		return;
	}
	// what lingers in a zone, by element
	const FString Element = ElementOf(Spell);
	if (Element == TEXT("fire"))
	{
		SpawnOn(Body, Fire, FVector::ZeroVector, FMath::Clamp(Radius / 150.0, 0.4, 3.0), FParams().Color(TEXT("Flame Color"), GlowOf(Spell)));
	}
	else if (Element == TEXT("poison") || Element == TEXT("dark") || Element == TEXT("wind"))
	{
		SpawnOn(Body, SmokePlume, FVector::ZeroVector, FMath::Clamp(Radius / 200.0, 0.4, 3.0), FParams().Color(TEXT("Smoke Color"), ColorOf(Spell)));
	}
	else if (Element == TEXT("lightning"))
	{
		SpawnOn(Body, Sparks, FVector::ZeroVector, FMath::Clamp(Radius / 150.0, 0.5, 3.0), FParams().Color(TEXT("Smoke Color"), ColorOf(Spell)));
	}
}

void SpellFx::AttachOrb(AActor* Body, const TSharedPtr<FJsonObject>& Spell)
{
	SpawnOn(Body, Core, FVector::ZeroVector, 1.2, FParams().Color(TEXT("Color"), GlowOf(Spell)).Color(TEXT("Color Secondary"), ColorOf(Spell)));
	if (SpellInterpreter::LookOf(Spell) == TEXT("column"))
	{
		SpawnOn(Body, Pillar, FVector::ZeroVector, 1.0, FParams().Color(TEXT("Color"), GlowOf(Spell)).Float(TEXT("Radius"), 100.0).Float(TEXT("Height"), 600.0));
	}
}

void SpellFx::Ray(UWorld* World, const FVector& Start, const FVector& End, const TSharedPtr<FJsonObject>& Spell)
{
	if (ElementOf(Spell) == TEXT("lightning"))
	{
		StopAfter(SpawnAt(World, Arc, Start, FRotator::ZeroRotator, 1.0, FParams().Vector(TEXT("PositionTarget"), End).Color(TEXT("Smoke Color"), ColorOf(Spell))), 0.35f);
	}
	else
	{
		SpawnAt(World, Tracer, Start, (End - Start).Rotation(), 1.0,
			FParams().Vector(TEXT("SpawnPosition"), Start).Vector(TEXT("Hit"), End).Float(TEXT("InitialSpeed"), 30000.0).Float(TEXT("TrailDuration"), 0.25));
	}
	Impact(World, End, Spell);
}

UNiagaraComponent* SpellFx::AttachState(AActor* Target, FName State)
{
	const FString Name = State.ToString();
	if (Name == TEXT("invisible"))
	{
		return nullptr; // the actor is hidden, and so is anything on it
	}
	if (Name == TEXT("burning"))
	{
		return SpawnOn(Target, Fire, FVector::ZeroVector, 0.6, FParams().Color(TEXT("Flame Color"), FLinearColor(4.f, 1.2f, 0.2f)));
	}
	if (Name == TEXT("poisoned"))
	{
		return SpawnOn(Target, SmokePlume, FVector::ZeroVector, 0.5, FParams().Color(TEXT("Smoke Color"), FLinearColor(0.3f, 0.9f, 0.1f)));
	}
	if (Name == TEXT("levitating"))
	{
		return SpawnOn(Target, Sparks, FVector(0.0, 0.0, -60.0), 0.8, FParams().Color(TEXT("Smoke Color"), FLinearColor(0.8f, 0.8f, 1.f)));
	}
	// the rest glow in the state's color; on a character, around its whole body
	if (USkeletalMeshComponent* Skeleton = Target->FindComponentByClass<USkeletalMeshComponent>())
	{
		if (UNiagaraComponent* Component = SpawnOn(Target, DebuffOnBody, FVector::ZeroVector, 1.0, FParams().Color(TEXT("Color"), StateColor(State))))
		{
			UNiagaraFunctionLibrary::OverrideSystemUserVariableSkeletalMeshComponent(Component, TEXT("SkeletalMesh"), Skeleton);
			return Component;
		}
	}
	return SpawnOn(Target, Core, FVector::ZeroVector, 1.5, FParams().Color(TEXT("Color"), StateColor(State) * 3.f).Color(TEXT("Color Secondary"), StateColor(State)));
}

void SpellFx::Heal(AActor* Target)
{
	SpawnAt(Target->GetWorld(), HealGlow, Target->GetActorLocation(), FRotator::ZeroRotator, 1.0, FParams().Color(TEXT("Color"), FLinearColor(0.3f, 3.f, 0.6f)));
}

void SpellFx::Teleport(UWorld* World, const FVector& From, const FVector& To)
{
	const FParams Params = FParams().Color(TEXT("Color"), FLinearColor(1.5f, 0.5f, 3.f));
	SpawnAt(World, Appear, From, FRotator::ZeroRotator, 1.0, Params);
	SpawnAt(World, Appear, To, FRotator::ZeroRotator, 1.0, Params);
}

void SpellFx::Vanish(UWorld* World, const FVector& Location, const FColor& Color)
{
	SpawnAt(World, ExplosionSmall, Location, FRotator::ZeroRotator, 0.6, FParams().Color(TEXT("Smoke Color"), FLinearColor(Color) * 0.5f));
}

void SpellFx::AttachAttack(AActor* Shot)
{
	const FLinearColor Red(4.f, 0.2f, 0.1f);
	SpawnOn(Shot, Core, FVector::ZeroVector, 0.6, FParams().Color(TEXT("Color"), Red).Color(TEXT("Color Secondary"), Red));
	SpawnOn(Shot, Sparks, FVector::ZeroVector, 0.6, FParams().Color(TEXT("Smoke Color"), FLinearColor(0.5f, 0.05f, 0.05f)));
}
