#pragma once

#include "CoreMinimal.h"

class FJsonObject;

/**
 *  What a spell's body and actions can refer to (spec §4.3, §4.5).
 *  Only lives on the stack while a body is created or a trigger runs.
 */
struct FSpellContext
{
	UWorld* World = nullptr;
	AActor* Caster = nullptr;

	/** `this`: the current body */
	FVector ThisLocation = FVector::ZeroVector;
	FVector ThisFacing = FVector::ForwardVector;
	AActor* ThisActor = nullptr;

	/** `subject`: the entity that caused the event, if the event has one */
	AActor* Subject = nullptr;

	/** `occupants`: everything inside the zone, if the body is a zone */
	TArray<AActor*> Occupants;

	/** Radius of a zone with linear falloff, 0 = no falloff */
	double FalloffRadius = 0.0;
};

/**
 *  Interprets Spell DSL programs. Walks the JSON directly because the language can still
 *  change until the freeze. Programs are trusted to have passed the validator: the checked
 *  fixtures, or SpellValidator for what a model wrote.
 */
namespace SpellInterpreter
{
	/** The folder with the valid fixtures: data/fixtures/valid */
	FString FixtureDir();

	/** Loads data/fixtures/valid/<Name>.json, nullptr if missing or not JSON. */
	TSharedPtr<FJsonObject> LoadFixture(const FString& Name);

	/** Casts a spell: creates its body in the caster's context. */
	void CastSpell(const TSharedPtr<FJsonObject>& Spell, AActor* Caster);

	/** Casts a spell as the player does: recasts if a body waits for that, and reports the cast on screen. */
	void CastNamed(const TSharedPtr<FJsonObject>& Spell, const FString& Name, AActor* Caster);

	/** Loads a fixture and casts it, reporting the cast on screen. */
	void CastFixture(const FString& Name, AActor* Caster);

	/** What the middle of the screen points at, up to 100 m away. */
	FVector AimPoint(AActor* Caster);

	/** Runs the actions of every trigger on the given event. */
	void RunTriggers(const TSharedPtr<FJsonObject>& Spell, const FString& Event, const FSpellContext& Context);

	/** Runs the actions of one trigger. */
	void RunTrigger(const TSharedPtr<FJsonObject>& Trigger, const TSharedPtr<FJsonObject>& Spell, const FSpellContext& Context);

	/** The targets a selector stands for in this context. */
	TArray<AActor*> FindTargets(const TSharedPtr<FJsonObject>& Selector, const FSpellContext& Context);

	/** What a `target_in_range` event finds right now. */
	TArray<AActor*> FindInRange(const TSharedPtr<FJsonObject>& On, const FSpellContext& Context);

	/** The world's entities touching a sphere (spec §4.7). Radius in cm. */
	TArray<AActor*> EntitiesNear(UWorld* World, const FVector& Center, double Radius);

	/** The entities inside a zone's shape. */
	TArray<AActor*> OccupantsOf(UWorld* World, const TSharedPtr<FJsonObject>& Shape, const FVector& Location, const FVector& Facing);

	/** Radius of a sphere around the shape's origin that contains all of it, in cm. */
	double ReachOf(const TSharedPtr<FJsonObject>& Shape);

	/** Half size of the box a barrier of this shape blocks with, in cm. */
	FVector BarrierExtentOf(const TSharedPtr<FJsonObject>& Shape);

	void DrawZone(UWorld* World, const TSharedPtr<FJsonObject>& Shape, const FVector& Location, const FVector& Facing, const FColor& Color, float Seconds);

	/** Where `at` is in this context. */
	FVector PlacementOf(const TSharedPtr<FJsonObject>& At, const FSpellContext& Context);

	/** The caster's horizontal looking direction. */
	FVector CasterFacing(AActor* Caster);

	/** Attaches the spell's `properties` to a body, e.g. a light. */
	void AddProperties(AActor* Body, const TSharedPtr<FJsonObject>& Spell);

	/** The color a spell is drawn in: style.color, else a color per style.element. */
	FColor SpellColor(const TSharedPtr<FJsonObject>& Spell);

	/** Writes to the log and to the screen. */
	void Report(const FString& Message, const FColor& Color = FColor::White);
}
