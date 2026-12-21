#pragma once

#include "CoreMinimal.h"

class AActor;
class FJsonObject;
class UNiagaraComponent;
class UWorld;

/**
 *  The visual effects of spells (Iteration 4), built on Epic's free Niagara Examples Pack
 *  (Content/NiagaraExamples, not in git: README.md says how to add it).
 *
 *  Generic on purpose: a model can write any spell, so effects are chosen from what the program
 *  says, not made per spell. The element picks a family (fire burns, lightning crackles, earth
 *  throws dirt, poison smokes green; the rest glow in their color), the body type and shape pick
 *  the system, and sizes come from the program's numbers. Every effect is optional: if a system
 *  is missing, nothing is spawned and the spell works as before.
 *
 *  Console: `spell.Fx 0` turns effects off, `spell.DebugDraw 1` brings the debug shapes back.
 */
namespace SpellFx
{
	bool DebugDraw();

	/** A projectile's look while it flies: a glowing core and a trail by element. SizeCm: how wide it hits. */
	void AttachTravel(AActor* Body, const TSharedPtr<FJsonObject>& Spell, double SizeCm);

	/** A small hit where a projectile or ray met something. */
	void Impact(UWorld* World, const FVector& Location, const TSharedPtr<FJsonObject>& Spell);

	/** An explosion of this radius, for effects on `area`. Spawned once per place and frame. */
	void Explosion(UWorld* World, const FVector& Location, double RadiusCm, const TSharedPtr<FJsonObject>& Spell);

	/** A `burst`: the shape flashes once, with an explosion for round shapes. */
	void Burst(UWorld* World, const FVector& Location, const FVector& Facing, const TSharedPtr<FJsonObject>& Shape, const TSharedPtr<FJsonObject>& Spell);

	/** A lasting `zone` or `barrier`: the shape's boundary in the element color, on the body. */
	void AttachArea(AActor* Body, const TSharedPtr<FJsonObject>& Shape, const TSharedPtr<FJsonObject>& Spell, bool bBarrier);

	/** An `orb`: a glow on the body. */
	void AttachOrb(AActor* Body, const TSharedPtr<FJsonObject>& Spell);

	/** A `ray` from Start to End. */
	void Ray(UWorld* World, const FVector& Start, const FVector& End, const TSharedPtr<FJsonObject>& Spell);

	/** A looping effect for a state on a target; the caller destroys it when the state ends. */
	UNiagaraComponent* AttachState(AActor* Target, FName State);

	void Heal(AActor* Target);
	void Teleport(UWorld* World, const FVector& From, const FVector& To);
	/** Where something vanished: a killed enemy, a destroyed crate. */
	void Vanish(UWorld* World, const FVector& Location, const FColor& Color);

	/** The red trail of an enemy's attack shot. */
	void AttachAttack(AActor* Shot);
}
