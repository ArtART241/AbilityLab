// Following a program through the schema, and capping its numbers.
// Port of harness/dsl/schema_walk.py and harness/dsl/cap.py.
//
// A oneOf branch is recognised by its discriminators: its constant fields ("type": "zone"); without
// those, its required fields with a word list ("anchor": wand_tip|caster|aim_point); without those,
// its single required key (the wrapped actions {"spawn": ...} and {"set_motion": ...}). A value
// means a branch if it has every discriminator with an allowed value; other keys don't count.

#include "SpellValidator.h"

namespace
{
	struct FDiscriminator
	{
		FString Key;
		/** nullptr: the key only has to be there. Otherwise a list of allowed values. */
		TArray<const FSpellJson*> Allowed;
		bool bAnyValue = false;
	};

	TArray<FDiscriminator> Discriminators(const FSpellJson& BranchSchema, const FSpellData& Data)
	{
		const FSpellJson& Branch = SpellValidator::Resolve(BranchSchema, Data);
		const FSpellJson* Properties = Branch.Find(TEXT("properties"));
		const FSpellJson* Required = Branch.Find(TEXT("required"));
		TArray<FDiscriminator> Found;

		for (int32 Index = 0; Properties && Index < Properties->Fields.Num(); ++Index)
		{
			const FSpellJson& Property = SpellValidator::Resolve(*Properties->Fields[Index].Value, Data);
			if (const FSpellJson* Const = Property.Find(TEXT("const")))
			{
				Found.Add({ Properties->Fields[Index].Key, { Const }, false });
			}
		}
		if (!Found.IsEmpty())
		{
			return Found;
		}

		for (int32 Index = 0; Required && Properties && Index < Required->Items.Num(); ++Index)
		{
			const FString& Key = Required->Items[Index]->String;
			const FSpellJson* PropertySchema = Properties->Find(Key);
			if (!PropertySchema)
			{
				continue;
			}
			if (const FSpellJson* Enum = SpellValidator::Resolve(*PropertySchema, Data).Find(TEXT("enum")))
			{
				FDiscriminator& Discriminator = Found.AddDefaulted_GetRef();
				Discriminator.Key = Key;
				for (const TSharedPtr<FSpellJson>& Item : Enum->Items)
				{
					Discriminator.Allowed.Add(Item.Get());
				}
			}
		}
		if (!Found.IsEmpty())
		{
			return Found;
		}

		if (Required && !Required->Items.IsEmpty())
		{
			Found.Add({ Required->Items[0]->String, {}, true });
		}
		return Found;
	}

	void CapWalk(FSpellJson& Value, const FSpellJson& SchemaIn, const FSpellData& Data, const FString& Path, TArray<FSpellCapped>& Out)
	{
		const FSpellJson& Schema = SpellValidator::Resolve(SchemaIn, Data);
		if (const FSpellJson* OneOf = Schema.Find(TEXT("oneOf")))
		{
			if (const FSpellJson* Branch = SpellValidator::MeantBranch(*OneOf, Value, Data))
			{
				CapWalk(Value, *Branch, Data, Path, Out);
			}
			return;
		}
		const FSpellJson* Type = Schema.Find(TEXT("type"));
		if (Value.IsNumber() && Type && (Type->String == TEXT("number") || Type->String == TEXT("integer")))
		{
			const FSpellJson* Minimum = Schema.Find(TEXT("minimum"));
			const FSpellJson* Maximum = Schema.Find(TEXT("maximum"));
			double Capped = Value.Number;
			if (Minimum && Value.Number < Minimum->Number)
			{
				Capped = Minimum->Number;
			}
			if (Maximum && Value.Number > Maximum->Number)
			{
				Capped = Maximum->Number;
			}
			if (Capped != Value.Number)
			{
				Out.Add({ Path, Value.Number, Capped });
				Value.Number = Capped;
			}
			return;
		}
		const FSpellJson* Properties = Schema.Find(TEXT("properties"));
		if (Value.IsObject() && Properties)
		{
			// in the schema's order, as Python walks it
			for (const TPair<FString, TSharedPtr<FSpellJson>>& Property : Properties->Fields)
			{
				if (FSpellJson* Child = Value.Find(Property.Key))
				{
					CapWalk(*Child, *Property.Value, Data, Path + TEXT(".") + Property.Key, Out);
				}
			}
			return;
		}
		const FSpellJson* Items = Schema.Find(TEXT("items"));
		if (Value.IsArray() && Items)
		{
			for (int32 Index = 0; Index < Value.Items.Num(); ++Index)
			{
				CapWalk(*Value.Items[Index], *Items, Data, FString::Printf(TEXT("%s[%d]"), *Path, Index), Out);
			}
		}
	}
}

const FSpellJson& SpellValidator::Resolve(const FSpellJson& Schema, const FSpellData& Data)
{
	const FSpellJson* Current = &Schema;
	while (const FSpellJson* Ref = Current->Find(TEXT("$ref")))
	{
		FString Name = Ref->String;
		Name.RemoveFromStart(TEXT("#/$defs/"));
		const FSpellJson* Target = Data.Definition(Name);
		if (!Target)
		{
			break;
		}
		Current = Target;
	}
	return *Current;
}

bool SpellValidator::Means(const FSpellJson& Branch, const FSpellJson& Value, const FSpellData& Data)
{
	if (!Value.IsObject())
	{
		return false;
	}
	const TArray<FDiscriminator> Keys = Discriminators(Branch, Data);
	if (Keys.IsEmpty())
	{
		return false;
	}
	for (const FDiscriminator& Key : Keys)
	{
		const FSpellJson* Field = Value.Find(Key.Key);
		if (!Field)
		{
			return false;
		}
		if (!Key.bAnyValue && !Key.Allowed.ContainsByPredicate([Field](const FSpellJson* Allowed) { return FSpellJson::DeepEqual(*Field, *Allowed); }))
		{
			return false;
		}
	}
	return true;
}

const FSpellJson* SpellValidator::MeantBranch(const FSpellJson& OneOf, const FSpellJson& Value, const FSpellData& Data)
{
	for (const TSharedPtr<FSpellJson>& Branch : OneOf.Items)
	{
		if (Means(*Branch, Value, Data))
		{
			return &Resolve(*Branch, Data);
		}
	}
	return nullptr;
}

void SpellValidator::CapNumbers(FSpellJson& Program, const FSpellData& Data, TArray<FSpellCapped>& Out)
{
	if (Program.IsObject())
	{
		CapWalk(Program, *Data.Schema, Data, TEXT("$"), Out);
	}
}
