// L3: can a broken output be repaired deterministically? Port of harness/dsl/salvage.py (v0.3).
//
// The repairs are the same: text around the first object goes, keys that don't exist in that part
// of the program go, empty optional lists and objects go. An event a body doesn't have stays, so
// such a spell fizzles: dropping it would silently remove what the spell does. Numbers need no
// repair, because every validation caps them. Wrong structure and wrong meaning are not guessed at.
// Which part of the schema a part of the program is follows SpellValidatorWalk.cpp, as in capping.

#include "SpellValidator.h"

namespace
{
	void Repair(FSpellJson& Value, const FSpellJson& SchemaIn, const FSpellData& Data, const FString& Path, TArray<FSpellRepair>& Repairs)
	{
		const FSpellJson& Schema = SpellValidator::Resolve(SchemaIn, Data);
		if (const FSpellJson* OneOf = Schema.Find(TEXT("oneOf")))
		{
			// parts of an unknown alternative stay as they are: which keys belong there can't be known
			if (const FSpellJson* Branch = SpellValidator::MeantBranch(*OneOf, Value, Data))
			{
				Repair(Value, *Branch, Data, Path, Repairs);
			}
			return;
		}
		const FSpellJson* Properties = Schema.Find(TEXT("properties"));
		if (Value.IsObject() && Properties)
		{
			const FSpellJson* Required = Schema.Find(TEXT("required"));
			TArray<FString> Keys;
			for (const TPair<FString, TSharedPtr<FSpellJson>>& Field : Value.Fields)
			{
				Keys.Add(Field.Key);
			}
			for (const FString& Key : Keys)
			{
				const FString KeyPath = Path + TEXT(".") + Key;
				const FSpellJson* Property = Properties->Find(Key);
				if (!Property)
				{
					if (!Key.StartsWith(TEXT("on_"), ESearchCase::CaseSensitive))
					{
						Value.Remove(Key);
						Repairs.Add({ TEXT("dropped_key"), KeyPath, TEXT("not part of the language here") });
					}
					continue;
				}
				const bool bRequired = Required && Required->Items.ContainsByPredicate([&Key](const TSharedPtr<FSpellJson>& Name)
				{
					return Name->String.Equals(Key, ESearchCase::CaseSensitive);
				});
				FSpellJson& Child = *Value.Find(Key);
				if (!bRequired && Child.IsEmptyContainer())
				{
					Value.Remove(Key);
					Repairs.Add({ TEXT("dropped_empty"), KeyPath, TEXT("empty, means the same as left out") });
				}
				else
				{
					Repair(Child, *Property, Data, KeyPath, Repairs);
				}
			}
			return;
		}
		const FSpellJson* Items = Schema.Find(TEXT("items"));
		if (Value.IsArray() && Items)
		{
			for (int32 Index = 0; Index < Value.Items.Num(); ++Index)
			{
				Repair(*Value.Items[Index], *Items, Data, FString::Printf(TEXT("%s[%d]"), *Path, Index), Repairs);
			}
		}
	}
}

FSpellSalvage SpellValidator::Salvage(const FString& Text)
{
	FSpellSalvage Result;

	const int32 Start = Text.Find(TEXT("{"), ESearchCase::CaseSensitive);
	int32 End = INDEX_NONE;
	FString Error;
	const TSharedPtr<FSpellJson> Program = Start == INDEX_NONE ? nullptr : FSpellJson::ParsePrefix(Text, Start, End, Error);
	if (!Program)
	{
		Result.Issues.Add({ TEXT("L3"), TEXT("no_json_object"), TEXT("$"), TEXT("no complete JSON object found") });
		return Result;
	}
	Result.Program = Program;

	if (!Text.Left(Start).TrimStartAndEnd().IsEmpty() || !Text.Mid(End).TrimStartAndEnd().IsEmpty())
	{
		Result.Repairs.Add({ TEXT("extracted_json"), TEXT("$"), FString::Printf(TEXT("removed %d characters before and %d after the object"), Start, Text.Len() - End) });
	}

	if (const FSpellData* Data = FSpellData::Get())
	{
		Repair(*Program, *Data->Schema, *Data, TEXT("$"), Result.Repairs);
	}

	const FSpellValidation Validation = ValidateProgram(Program);
	Result.bValid = Validation.bValid;
	Result.Issues = Validation.Issues;
	return Result;
}
