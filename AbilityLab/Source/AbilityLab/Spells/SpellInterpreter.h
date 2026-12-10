#pragma once

#include "CoreMinimal.h"

class FJsonObject;
class FJsonValue;

/**
 *  What a spell's body and actions can refer to (spec §4.3, §4.5).
 *  Only lives on the stack while a body is created or a trigger runs.
 */
struct FSpellContext
{
	UWorld* World = nullptr;
	AActor* Caster = nullptr;

	/** `this`: the current body, or what it hit (anchor `this`, center of `area`) */
	FVector ThisLocation = FVector::ZeroVector;
	FVector ThisFacing = FVector::ForwardVector;
	AActor* ThisActor = nullptr;

	/** `subject`: the entity that caused the event, if the event has one */
	AActor* Subject = nullptr;

	/** `occupants`: everything inside the zone or burst */
	TArray<AActor*> Occupants;

	/** Radius of a zone with linear falloff, 0 = no falloff */
	double FalloffRadius = 0.0;
};

/**
 *  Interprets Spell DSL v0.3 programs (docs/dsl-v0.3-draft.md). Walks the JSON directly because
 *  the language can still change until the freeze. Programs are trusted to have passed the
 *  validator: the checked fixtures, or SpellValidator for what a model wrote.
 *
 *  "Spell" below is always {name, style, body}. A spawned body has no name or style of its own
 *  (decision 7): it runs as a spell with the cast spell's name and style and its own body.
 */
namespace SpellInterpreter
{
	/** The folder with the valid fixtures: data/fixtures/valid */
	FString FixtureDir();

	/** The folder with the experiment's reference fixtures: experiments/corpus/references */
	FString ReferenceDir();

	/** Loads data/fixtures/valid/<Name>.json, if nothing found then loads from experiments/corpus/references/<Name>.json, finally nullptr if both missing or not JSON. */
	TSharedPtr<FJsonObject> LoadFixture(const FString& Name);

	/** Casts a spell: creates its body in the caster's context. */
	void CastSpell(const TSharedPtr<FJsonObject>& Spell, AActor* Caster);

	/** Casts a spell as the player does: recasts if a body waits for that, and reports the cast on screen. */
	void CastNamed(const TSharedPtr<FJsonObject>& Spell, const FString& Name, AActor* Caster);

	/** Loads a fixture and casts it, reporting the cast on screen. */
	void CastFixture(const FString& Name, AActor* Caster);

	/** What the middle of the screen points at, up to 100 m away. */
	FVector AimPoint(AActor* Caster);

	/** The spell's body. */
	TSharedPtr<FJsonObject> BodyOf(const TSharedPtr<FJsonObject>& Spell);

	/** The body's `on_<Event>` field, nullptr if it has none. Its actions are the field itself or its `do`. */
	TSharedPtr<FJsonValue> EventOf(const TSharedPtr<FJsonObject>& Spell, const FString& Event);

	/** Runs the actions of the body's `on_<Event>`, if it has that event. */
	void RunTriggers(const TSharedPtr<FJsonObject>& Spell, const FString& Event, const FSpellContext& Context);

	/** Runs a list of actions in order. */
	void RunActions(const TArray<TSharedPtr<FJsonValue>>& Actions, const TSharedPtr<FJsonObject>& Spell, const FSpellContext& Context);

	/** The targets a selector stands for in this context. */
	TArray<AActor*> FindTargets(const TSharedPtr<FJsonObject>& Selector, const FSpellContext& Context);

	/** Whether an actor passes a filter: `tags` any of, `states` any of, `exclude_caster`. A null filter passes all. */
	bool PassesFilter(const AActor* Actor, const TSharedPtr<FJsonObject>& Filter, const FSpellContext& Context);

	/**
	 *  The closest entity within RangeMetres of Center that passes the filter, for `on_near` and
	 *  the `seek` motion. Never the caster or the body itself: they are always near.
	 */
	AActor* NearestEntity(const FSpellContext& Context, const FVector& Center, double RangeMetres, const TSharedPtr<FJsonObject>& Filter);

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

	/** Attaches the body's `light`, if it has one. */
	void AddLight(AActor* Body, const TSharedPtr<FJsonObject>& Spell);

	/** The body's `look`, empty if it has none. */
	FString LookOf(const TSharedPtr<FJsonObject>& Spell);

	/**
	 *  Draws a `look` as a debug shape (v0.3). Presentation only, until there is real art:
	 *  sphere, ring, spear, shard, rock, bubble, string, blade, portal, beam, column, cloud.
	 *  An empty look is a sphere. Size in cm.
	 */
	void DrawLook(UWorld* World, const FString& Look, const FVector& Location, const FVector& Facing, double Size, const FColor& Color, float Seconds = -1.f);

	/** The color a spell is drawn in: style.color, else a color per style.element. */
	FColor SpellColor(const TSharedPtr<FJsonObject>& Spell);

	/** Writes to the log and to the screen. */
	void Report(const FString& Message, const FColor& Color = FColor::White);
}
