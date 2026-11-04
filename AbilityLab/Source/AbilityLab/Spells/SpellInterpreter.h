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
 *  Interprets Spell DSL programs (first slice: self, ray, projectile, burst zone;
 *  damage, impulse, destroy). Walks the JSON directly because the language can still
 *  change until the freeze. Programs are trusted to have passed the Python validator;
 *  the C++ validator comes after the freeze.
 */
namespace SpellInterpreter
{
	/** The folder with the valid fixtures: data/fixtures/valid */
	FString FixtureDir();

	/** Loads data/fixtures/valid/<Name>.json, nullptr if missing or not JSON. */
	TSharedPtr<FJsonObject> LoadFixture(const FString& Name);

	/** Casts a spell: creates its body in the caster's context. */
	void CastSpell(const TSharedPtr<FJsonObject>& Spell, AActor* Caster);

	/** Loads a fixture and casts it, reporting the cast on screen. */
	void CastFixture(const FString& Name, AActor* Caster);

	/** What the middle of the screen points at, up to 100 m away. */
	FVector AimPoint(AActor* Caster);

	/** Runs the actions of every trigger on the given event. */
	void RunTriggers(const TSharedPtr<FJsonObject>& Spell, const FString& Event, const FSpellContext& Context);

	/** The color a spell is drawn in: style.color, else a color per style.element. */
	FColor SpellColor(const TSharedPtr<FJsonObject>& Spell);

	/** Writes to the log and to the screen. */
	void Report(const FString& Message, const FColor& Color = FColor::White);
}
