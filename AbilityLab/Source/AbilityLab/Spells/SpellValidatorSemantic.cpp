// L2: the rules the schema can't express. Port of harness/dsl/semantic.py, function by function.
// Runs only on programs that passed L1, so the structure can be relied on.

#include "SpellValidator.h"

namespace
{
	class FSemanticCheck
	{
	public:
		FSemanticCheck(const FSpellData& InData, TArray<FSpellIssue>& InOut)
			: Data(InData), Out(InOut)
		{
		}

		void CheckSpell(const FSpellJson& Spell, const FString& Path, const FString& ParentEvent)
		{
			const FSpellJson& Body = *Spell.Find(TEXT("body"));
			CheckBody(Body, Path + TEXT(".body"), ParentEvent, Path != TEXT("$"));

			const FSpellJson* Triggers = Spell.Find(TEXT("triggers"));
			for (int32 Index = 0; Triggers && Index < Triggers->Items.Num(); ++Index)
			{
				const FSpellJson& Trigger = *Triggers->Items[Index];
				const FString TriggerPath = FString::Printf(TEXT("%s.triggers[%d]"), *Path, Index);
				const FSpellJson& On = *Trigger.Find(TEXT("on"));
				const FString Event = On.StringOf(TEXT("event"));

				CheckEvent(Event, Body, TriggerPath + TEXT(".on.event"));
				if (Event == TEXT("target_in_range"))
				{
					CheckSelector(*On.Find(TEXT("target")), TriggerPath + TEXT(".on.target"), Event, Body, true);
				}

				const FSpellJson& Actions = *Trigger.Find(TEXT("actions"));
				for (int32 ActionIndex = 0; ActionIndex < Actions.Items.Num(); ++ActionIndex)
				{
					const FSpellJson& Action = *Actions.Items[ActionIndex];
					const FString ActionPath = FString::Printf(TEXT("%s.actions[%d]"), *TriggerPath, ActionIndex);
					if (Action.Has(TEXT("effect")))
					{
						CheckEffect(Action, ActionPath, Event, Body);
					}
					else if (const FSpellJson* Motion = Action.Find(TEXT("set_motion")))
					{
						CheckSetMotion(*Motion, ActionPath, Event, Body);
					}
					else if (const FSpellJson* Spawn = Action.Find(TEXT("spawn")))
					{
						CheckSpell(*Spawn->Find(TEXT("spell")), ActionPath + TEXT(".spawn.spell"), Event);
					}
				}
			}
		}

		void CheckEmptyObjects(const FSpellJson& Node, const FString& Path)
		{
			if (Node.IsObject())
			{
				if (Node.Fields.IsEmpty())
				{
					Add(TEXT("empty_object"), Path, TEXT("empty object; leave the field out instead"));
				}
				for (const TPair<FString, TSharedPtr<FSpellJson>>& Field : Node.Fields)
				{
					CheckEmptyObjects(*Field.Value, Path + TEXT(".") + Field.Key);
				}
			}
			else if (Node.IsArray())
			{
				for (int32 Index = 0; Index < Node.Items.Num(); ++Index)
				{
					CheckEmptyObjects(*Node.Items[Index], FString::Printf(TEXT("%s[%d]"), *Path, Index));
				}
			}
		}

		/** Upper bound of the bodies a spell creates: its own plus everything its triggers spawn. */
		int64 PotentialBodies(const FSpellJson& Spell) const
		{
			const FSpellJson& Body = *Spell.Find(TEXT("body"));
			const int64 Instances = BodyType(Body) == TEXT("projectile") ? static_cast<int64>(BodyNumber(Body, TEXT("count"))) : 1;
			const int64 Own = BodyType(Body) == TEXT("self") ? 0 : Instances;

			int64 SpawnedPerInstance = 0;
			if (const FSpellJson* Triggers = Spell.Find(TEXT("triggers")))
			{
				for (const TSharedPtr<FSpellJson>& Trigger : Triggers->Items)
				{
					int64 PerFiring = 0;
					for (const TSharedPtr<FSpellJson>& Action : Trigger->Find(TEXT("actions"))->Items)
					{
						if (const FSpellJson* Spawn = Action->Find(TEXT("spawn")))
						{
							PerFiring += PotentialBodies(*Spawn->Find(TEXT("spell")));
						}
					}
					if (PerFiring > 0)
					{
						SpawnedPerInstance += Firings(*Trigger->Find(TEXT("on")), Body) * PerFiring;
					}
				}
			}
			return Own + Instances * SpawnedPerInstance;
		}

		void Add(const FString& Rule, const FString& Path, const FString& Message)
		{
			Out.Add({ TEXT("L2"), Rule, Path, Message });
		}

	private:
		static FString BodyType(const FSpellJson& Body)
		{
			return Body.StringOf(TEXT("type"));
		}

		/** A number from an object, or its documented default from the schema (vocab.with_defaults). */
		double NumberOrDefault(const FSpellJson* Object, const FString& DefinitionName, const FString& Field) const
		{
			if (const FSpellJson* Value = Object ? Object->Find(Field) : nullptr)
			{
				return Value->Number;
			}
			const FSpellJson* Definition = Data.Definition(DefinitionName);
			const FSpellJson* Properties = Definition ? Definition->Find(TEXT("properties")) : nullptr;
			const FSpellJson* Property = Properties ? Properties->Find(Field) : nullptr;
			const FSpellJson* Default = Property ? Property->Find(TEXT("default")) : nullptr;
			return Default ? Default->Number : 0.0;
		}

		double BodyNumber(const FSpellJson& Body, const FString& Field) const
		{
			return NumberOrDefault(&Body, TEXT("body_") + BodyType(Body), Field);
		}

		// --- per spell ------------------------------------------------------------------

		void CheckBody(const FSpellJson& Body, const FString& Path, const FString& ParentEvent, bool bSpawned)
		{
			const FSpellJson* At = Body.Find(TEXT("at"));
			const FString Anchor = At ? At->StringOf(TEXT("anchor")) : FString();
			if (!bSpawned && (Anchor == TEXT("this") || Anchor == TEXT("subject")))
			{
				Add(TEXT("anchor_context"), Path + TEXT(".at.anchor"), FString::Printf(TEXT("the cast spell has no parent body or event, so '%s' is undefined; use caster, wand_tip or aim_point"), *Anchor));
			}
			if (bSpawned && Anchor == TEXT("subject") && !HasSubject(ParentEvent))
			{
				Add(TEXT("anchor_context"), Path + TEXT(".at.anchor"), FString::Printf(TEXT("the spawning event '%s' has no subject"), *ParentEvent));
			}

			if (BodyType(Body) == TEXT("projectile"))
			{
				const double Count = BodyNumber(Body, TEXT("count"));
				const FSpellJson* Formation = Body.Find(TEXT("formation"));
				if (Count > 1 && !Formation)
				{
					Add(TEXT("formation_count"), Path, TEXT("count > 1 needs a formation"));
				}
				const FString Kind = Formation ? Formation->StringOf(TEXT("kind")) : TEXT("single");
				if (Count == 1 && Kind != TEXT("single"))
				{
					Add(TEXT("formation_count"), Path + TEXT(".formation"), FString::Printf(TEXT("a %s formation needs count > 1"), *Kind));
				}
				const FSpellJson* Motion = Body.Find(TEXT("motion"));
				if (Motion && Motion->StringOf(TEXT("kind")) == TEXT("seek"))
				{
					CheckNearestRange(*Motion->Find(TEXT("target")), Path + TEXT(".motion.target"));
				}
			}

			const FSpellJson* Shape = Body.Find(TEXT("shape"));
			if (Shape && Shape->StringOf(TEXT("kind")) == TEXT("ring") && Shape->Find(TEXT("inner"))->Number >= Shape->Find(TEXT("outer"))->Number)
			{
				Add(TEXT("ring_radii"), Path + TEXT(".shape"), TEXT("a ring's inner radius must be smaller than its outer radius"));
			}
		}

		// --- events ---------------------------------------------------------------------

		static bool HasSubject(const FString& Event)
		{
			return Event == TEXT("hit") || Event == TEXT("enter") || Event == TEXT("target_in_range");
		}

		static bool HasLifetime(const FSpellJson& Body)
		{
			const FString Kind = BodyType(Body);
			return Kind == TEXT("orb") || Kind == TEXT("barrier")
				|| (Kind == TEXT("zone") && Body.Find(TEXT("duration"))->Number > 0)
				|| (Kind == TEXT("projectile") && Body.Has(TEXT("lifetime")));
		}

		void CheckEvent(const FString& Event, const FSpellJson& Body, const FString& Path)
		{
			const FString Kind = BodyType(Body);
			if (Kind == TEXT("zone") && Body.Find(TEXT("duration"))->Number == 0 && Event != TEXT("start"))
			{
				Add(TEXT("burst_zone_events"), Path, FString::Printf(TEXT("a zone with duration 0 is a single burst; '%s' never fires, only 'start'"), *Event));
				return;
			}

			bool bFires = true;
			FString Needs;
			if (Event == TEXT("hit"))
			{
				bFires = Kind == TEXT("ray") || Kind == TEXT("projectile");
				Needs = TEXT("a ray or projectile");
			}
			else if (Event == TEXT("stop"))
			{
				const FSpellJson* Modifiers = Body.Find(TEXT("modifiers"));
				bFires = Kind == TEXT("projectile") && Modifiers && Modifiers->Has(TEXT("stop_on"));
				Needs = TEXT("a projectile with modifiers.stop_on");
			}
			else if (Event == TEXT("expire") || Event == TEXT("recast"))
			{
				bFires = HasLifetime(Body);
				Needs = TEXT("a body with lifetime or duration");
			}
			else if (Event == TEXT("every"))
			{
				bFires = Kind == TEXT("zone") || Kind == TEXT("orb") || Kind == TEXT("projectile");
				Needs = TEXT("a zone, orb or projectile");
			}
			else if (Event == TEXT("enter"))
			{
				bFires = Kind == TEXT("zone");
				Needs = TEXT("a zone");
			}
			else if (Event == TEXT("target_in_range"))
			{
				bFires = Kind == TEXT("projectile") || Kind == TEXT("orb");
				Needs = TEXT("a projectile or orb");
			}
			if (!bFires)
			{
				Add(TEXT("event_body"), Path, FString::Printf(TEXT("'%s' never fires on this '%s' body; it needs %s"), *Event, *Kind, *Needs));
			}
		}

		// --- actions and selectors ------------------------------------------------------

		void CheckEffect(const FSpellJson& Effect, const FString& Path, const FString& Event, const FSpellJson& Body)
		{
			const FSpellJson& Target = *Effect.Find(TEXT("target"));
			CheckSelector(Target, Path + TEXT(".target"), Event, Body, false);

			const FString Name = Effect.StringOf(TEXT("effect"));
			TArray<FString> Allowed;
			if (Name == TEXT("destroy"))
			{
				Allowed = { TEXT("Destructible") };
			}
			else if (Name == TEXT("kill"))
			{
				Allowed = { TEXT("Creature") };
			}
			else if (Name == TEXT("teleport") && Target.StringOf(TEXT("select")) != TEXT("caster"))
			{
				Allowed = { TEXT("Creature"), TEXT("Movable") };
			}
			if (!Allowed.IsEmpty() && !FilterRequires(Target, Allowed))
			{
				Add(TEXT("required_filter"), Path + TEXT(".target"), FString::Printf(TEXT("'%s' needs a target filter on %s"), *Name, *FString::Join(Allowed, TEXT(" or "))));
			}
		}

		void CheckSetMotion(const FSpellJson& Motion, const FString& Path, const FString& Event, const FSpellJson& Body)
		{
			const FString Kind = BodyType(Body);
			if (Kind != TEXT("projectile") && Kind != TEXT("orb"))
			{
				Add(TEXT("set_motion_body"), Path, FString::Printf(TEXT("set_motion needs a projectile or orb, not a '%s'"), *Kind));
			}
			if (Motion.StringOf(TEXT("kind")) == TEXT("seek"))
			{
				CheckSelector(*Motion.Find(TEXT("target")), Path + TEXT(".set_motion.target"), Event, Body, false);
			}
		}

		void CheckSelector(const FSpellJson& Selector, const FString& Path, const FString& Event, const FSpellJson& Body, bool bEventTarget)
		{
			const FString Select = Selector.StringOf(TEXT("select"));
			if (Select == TEXT("subject") && !HasSubject(Event) && !bEventTarget)
			{
				Add(TEXT("subject_unavailable"), Path + TEXT(".select"), FString::Printf(TEXT("'%s' has no subject; use caster, this or occupants"), *Event));
			}
			if (Select == TEXT("occupants") && BodyType(Body) != TEXT("zone"))
			{
				Add(TEXT("occupants_without_zone"), Path + TEXT(".select"), FString::Printf(TEXT("'occupants' needs a zone body, not a '%s'"), *BodyType(Body)));
			}
			if (!bEventTarget) // as target_in_range's own target, the event's range applies
			{
				CheckNearestRange(Selector, Path);
			}
		}

		void CheckNearestRange(const FSpellJson& Selector, const FString& Path)
		{
			if (Selector.StringOf(TEXT("select")) == TEXT("nearest") && !Selector.Has(TEXT("range")))
			{
				Add(TEXT("nearest_range"), Path, TEXT("'nearest' needs a range"));
			}
		}

		/** True if the filter guarantees the target carries one of the allowed tags. */
		static bool FilterRequires(const FSpellJson& Selector, const TArray<FString>& Allowed)
		{
			const FSpellJson* Filter = Selector.Find(TEXT("filter"));
			if (!Filter)
			{
				return false;
			}
			if (const FSpellJson* TagsAll = Filter->Find(TEXT("tags_all")))
			{
				for (const TSharedPtr<FSpellJson>& Tag : TagsAll->Items)
				{
					if (Allowed.Contains(Tag->String))
					{
						return true;
					}
				}
			}
			const FSpellJson* TagsAny = Filter->Find(TEXT("tags_any"));
			if (!TagsAny || TagsAny->Items.IsEmpty())
			{
				return false;
			}
			for (const TSharedPtr<FSpellJson>& Tag : TagsAny->Items)
			{
				if (!Allowed.Contains(Tag->String))
				{
					return false;
				}
			}
			return true;
		}

		// --- whole-program rules --------------------------------------------------------

		/** How often a trigger can fire per body instance. */
		int64 Firings(const FSpellJson& On, const FSpellJson& Body) const
		{
			const FString Event = On.StringOf(TEXT("event"));
			if (Event == TEXT("every"))
			{
				return static_cast<int64>(FMath::FloorToDouble(Lifespan(Body) / On.Find(TEXT("interval"))->Number + 1e-9));
			}
			if (Event == TEXT("hit") && BodyType(Body) == TEXT("projectile"))
			{
				const FSpellJson* Modifiers = Body.Find(TEXT("modifiers"));
				return 1 + static_cast<int64>(NumberOrDefault(Modifiers, TEXT("modifiers"), TEXT("pierce")))
					+ static_cast<int64>(NumberOrDefault(Modifiers, TEXT("modifiers"), TEXT("bounce")));
			}
			// DECISION (as in semantic.py): `enter` counts once, although it fires per entering entity
			return 1;
		}

		double Lifespan(const FSpellJson& Body) const
		{
			const FString Kind = BodyType(Body);
			if (Kind == TEXT("zone"))
			{
				return Body.Find(TEXT("duration"))->Number;
			}
			if (Kind == TEXT("orb") || Kind == TEXT("barrier"))
			{
				return Body.Find(TEXT("lifetime"))->Number;
			}
			if (Kind == TEXT("projectile"))
			{
				const FSpellJson* Lifetime = Body.Find(TEXT("lifetime"));
				return Lifetime ? Lifetime->Number : BodyNumber(Body, TEXT("max_range")) / Body.Find(TEXT("speed"))->Number;
			}
			return 0.0;
		}

		const FSpellData& Data;
		TArray<FSpellIssue>& Out;
	};
}

void SpellValidator::AddSemanticIssues(const FSpellJson& Program, const FSpellData& Data, TArray<FSpellIssue>& Out)
{
	FSemanticCheck Check(Data, Out);
	Check.CheckSpell(Program, TEXT("$"), FString());
	Check.CheckEmptyObjects(Program, TEXT("$"));

	const FSpellJson* BudgetValue = Data.Runtime->Find(TEXT("entity_budget"));
	const int64 Budget = BudgetValue ? static_cast<int64>(BudgetValue->Number) : 0;
	const int64 Bodies = Check.PotentialBodies(Program);
	if (Bodies > Budget)
	{
		Check.Add(TEXT("entity_budget"), TEXT("$"), FString::Printf(TEXT("this spell can create up to %lld bodies, the budget is %lld"), Bodies, Budget));
	}
}
