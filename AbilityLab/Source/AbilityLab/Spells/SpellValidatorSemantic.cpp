// L2: the rules the schema can't express. Port of harness/dsl/semantic.py (v0.3).
//
// In v0.3 almost every rule is part of the schema, so two remain, and both need the whole program:
//   no_effect      the cast body does nothing and shows nothing
//   entity_budget  the spell can create more bodies than the engine allows
// Runs only on programs that passed L1, so the structure can be relied on.

#include "SpellValidator.h"

namespace
{
	/** semantic.py: DEFAULT_MAX_RANGE, how far a projectile flies without max_range or lifetime. */
	constexpr double DefaultMaxRange = 100.0;

	/** semantic.py: events(). The actions of one event: its list, or its `do`. */
	const FSpellJson* ActionsOf(const FSpellJson& Event)
	{
		return Event.IsArray() ? &Event : Event.Find(TEXT("do"));
	}

	bool IsEvent(const FString& Key)
	{
		return Key.StartsWith(TEXT("on_"), ESearchCase::CaseSensitive);
	}

	bool HasEffect(const FSpellJson& Body)
	{
		if (Body.StringOf(TEXT("type")) == TEXT("barrier") || Body.Has(TEXT("light")))
		{
			return true;
		}
		for (const TPair<FString, TSharedPtr<FSpellJson>>& Field : Body.Fields)
		{
			const FSpellJson* Actions = IsEvent(Field.Key) ? ActionsOf(*Field.Value) : nullptr;
			if (Actions && !Actions->Items.IsEmpty())
			{
				return true;
			}
		}
		return false;
	}

	double NumberOr(const FSpellJson& Object, const TCHAR* Key, double Default)
	{
		const FSpellJson* Value = Object.Find(Key);
		return Value ? Value->Number : Default;
	}

	double Lifespan(const FSpellJson& Body)
	{
		const FString Kind = Body.StringOf(TEXT("type"));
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
			return Lifetime ? Lifetime->Number : NumberOr(Body, TEXT("max_range"), DefaultMaxRange) / Body.Find(TEXT("speed"))->Number;
		}
		return 0.0;
	}

	int64 Firings(const FString& Key, const FSpellJson& Event, const FSpellJson& Body)
	{
		if (Key == TEXT("on_every"))
		{
			return static_cast<int64>(FMath::FloorToDouble(Lifespan(Body) / Event.Find(TEXT("interval"))->Number + 1e-9));
		}
		if (Key == TEXT("on_hit") && Body.StringOf(TEXT("type")) == TEXT("projectile"))
		{
			return 1 + static_cast<int64>(NumberOr(Body, TEXT("pierce"), 0.0)) + static_cast<int64>(NumberOr(Body, TEXT("bounce"), 0.0));
		}
		return 1;
	}

	/** Upper bound of the bodies a body creates: itself (times its formation) plus everything it spawns. */
	int64 PotentialBodies(const FSpellJson& Body)
	{
		const FSpellJson* Formation = Body.Find(TEXT("formation"));
		const int64 Instances = Formation ? static_cast<int64>(NumberOr(*Formation, TEXT("count"), 1.0)) : 1;
		const int64 Own = Body.StringOf(TEXT("type")) == TEXT("self") ? 0 : Instances;

		int64 Spawned = 0;
		for (const TPair<FString, TSharedPtr<FSpellJson>>& Field : Body.Fields)
		{
			const FSpellJson* Actions = IsEvent(Field.Key) ? ActionsOf(*Field.Value) : nullptr;
			if (!Actions)
			{
				continue;
			}
			int64 PerFiring = 0;
			for (const TSharedPtr<FSpellJson>& Action : Actions->Items)
			{
				if (const FSpellJson* Spawn = Action->Find(TEXT("spawn")))
				{
					PerFiring += PotentialBodies(*Spawn);
				}
			}
			if (PerFiring > 0)
			{
				Spawned += Firings(Field.Key, *Field.Value, Body) * PerFiring;
			}
		}
		return Own + Instances * Spawned;
	}
}

void SpellValidator::AddSemanticIssues(const FSpellJson& Program, const FSpellData& Data, TArray<FSpellIssue>& Out)
{
	const FSpellJson& Body = *Program.Find(TEXT("body"));
	if (!HasEffect(Body))
	{
		Out.Add({ TEXT("L2"), TEXT("no_effect"), TEXT("$.body"),
			FString::Printf(TEXT("this %s has no event and no light, so it does nothing"), *Body.StringOf(TEXT("type"))) });
	}

	const FSpellJson* BudgetValue = Data.Runtime->Find(TEXT("entity_budget"));
	const int64 Budget = BudgetValue ? static_cast<int64>(BudgetValue->Number) : 0;
	const int64 Bodies = PotentialBodies(Body);
	if (Bodies > Budget)
	{
		Out.Add({ TEXT("L2"), TEXT("entity_budget"), TEXT("$"),
			FString::Printf(TEXT("this spell can create up to %lld bodies, the budget is %lld"), Bodies, Budget) });
	}
}
