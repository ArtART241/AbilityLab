// L3: can a broken output be repaired deterministically? Port of harness/dsl/salvage.py.
//
// The repairs are the same: text around the first object goes, unknown keys go, numbers are
// clamped, empty optional lists and objects go. Wrong structure and wrong meaning are not guessed
// at. Python walks vocab.py; this walks the generated schema, which says the same.

#include "SpellValidator.h"

namespace
{
	class FRepairer
	{
	public:
		FRepairer(const FSpellData& InData, TArray<FSpellRepair>& InRepairs)
			: Data(InData), Repairs(InRepairs)
		{
		}

		void RepairStruct(FSpellJson& Object, const FSpellJson& Struct, const FString& Path)
		{
			const FSpellJson* Properties = Struct.Find(TEXT("properties"));
			const FSpellJson* Required = Struct.Find(TEXT("required"));

			TArray<FString> Keys;
			for (const TPair<FString, TSharedPtr<FSpellJson>>& Field : Object.Fields)
			{
				Keys.Add(Field.Key);
			}
			for (const FString& Key : Keys)
			{
				const FString KeyPath = Path + TEXT(".") + Key;
				const FSpellJson* Property = Properties ? Properties->Find(Key) : nullptr;
				if (!Property)
				{
					Object.Remove(Key);
					Repairs.Add({ TEXT("dropped_key"), KeyPath, TEXT("not part of the language here") });
					continue;
				}
				if (Property->Has(TEXT("const")))
				{
					continue; // the tag
				}
				FSpellJson& Value = *Object.Find(Key);
				const bool bRequired = Required && Required->Items.ContainsByPredicate([&Key](const TSharedPtr<FSpellJson>& Name)
				{
					return Name->String.Equals(Key, ESearchCase::CaseSensitive);
				});
				if (!bRequired && Value.IsEmptyContainer())
				{
					Object.Remove(Key);
					Repairs.Add({ TEXT("dropped_empty"), KeyPath, TEXT("empty, means the same as left out") });
				}
				else
				{
					RepairValue(Value, *Property, KeyPath);
				}
			}
		}

	private:
		void RepairValue(FSpellJson& Value, const FSpellJson& Schema, const FString& Path)
		{
			if (const FSpellJson* Ref = Schema.Find(TEXT("$ref")))
			{
				if (Value.IsObject())
				{
					FString Name = Ref->String;
					Name.RemoveFromStart(TEXT("#/$defs/"));
					RepairDefinition(Value, Name, Path);
				}
				return;
			}
			const FSpellJson* Minimum = Schema.Find(TEXT("minimum"));
			const FSpellJson* Maximum = Schema.Find(TEXT("maximum"));
			if (Minimum && Maximum)
			{
				if (Value.IsNumber())
				{
					const double Clamped = FMath::Max(Minimum->Number, FMath::Min(Maximum->Number, Value.Number));
					if (Clamped != Value.Number)
					{
						Repairs.Add({ TEXT("clamped_number"), Path, FString::Printf(TEXT("%g -> %g"), Value.Number, Clamped) });
						Value.Number = Clamped;
					}
				}
				return;
			}
			if (const FSpellJson* Items = Schema.Find(TEXT("items")))
			{
				if (Value.IsArray())
				{
					for (int32 Index = 0; Index < Value.Items.Num(); ++Index)
					{
						RepairValue(*Value.Items[Index], *Items, FString::Printf(TEXT("%s[%d]"), *Path, Index));
					}
				}
			}
		}

		void RepairDefinition(FSpellJson& Object, const FString& Name, const FString& Path)
		{
			const FSpellJson* Definition = Data.Definition(Name);
			if (!Definition)
			{
				return;
			}
			const FSpellJson* Branches = Definition->Find(TEXT("oneOf"));
			if (!Branches)
			{
				RepairStruct(Object, *Definition, Path);
			}
			else if (Name.StartsWith(TEXT("action_"), ESearchCase::CaseSensitive))
			{
				RepairAction(Object, *Branches, Path);
			}
			else
			{
				RepairVariant(Object, *Branches, Path);
			}
		}

		void RepairAction(FSpellJson& Object, const FSpellJson& Branches, const FString& Path)
		{
			if (Object.Has(TEXT("spawn")))
			{
				// Past the depth limit this level's action has no spawn. Python repairs inside it all
				// the same before L1 rejects it, so use the outermost level's definition for that.
				const FSpellJson* Branch = BranchWithKey(Branches, TEXT("spawn"));
				RepairStruct(Object, Branch ? *Branch : *Data.Definition(TEXT("spawn_action_0")), Path);
			}
			else if (Object.Has(TEXT("set_motion")))
			{
				RepairStruct(Object, *Data.Definition(TEXT("set_motion_action")), Path);
			}
			else
			{
				RepairVariant(Object, Branches, Path);
			}
		}

		const FSpellJson* BranchWithKey(const FSpellJson& Branches, const FString& Key) const
		{
			for (const TSharedPtr<FSpellJson>& Branch : Branches.Items)
			{
				FString Name = Branch->StringOf(TEXT("$ref"));
				Name.RemoveFromStart(TEXT("#/$defs/"));
				const FSpellJson* Definition = Data.Definition(Name);
				const FSpellJson* Properties = Definition ? Definition->Find(TEXT("properties")) : nullptr;
				if (Properties && Properties->Has(Key) && !Properties->Find(Key)->Has(TEXT("const")))
				{
					return Definition;
				}
			}
			return nullptr;
		}

		/** Objects of an unknown variant stay as they are: which fields belong there can't be known. */
		void RepairVariant(FSpellJson& Object, const FSpellJson& Branches, const FString& Path)
		{
			for (const TSharedPtr<FSpellJson>& Branch : Branches.Items)
			{
				FString Name = Branch->StringOf(TEXT("$ref"));
				Name.RemoveFromStart(TEXT("#/$defs/"));
				const FSpellJson* Definition = Data.Definition(Name);
				const FSpellJson* Properties = Definition ? Definition->Find(TEXT("properties")) : nullptr;
				if (!Properties)
				{
					continue;
				}
				for (const TPair<FString, TSharedPtr<FSpellJson>>& Property : Properties->Fields)
				{
					const FSpellJson* Const = Property.Value->Find(TEXT("const"));
					const FSpellJson* Tag = Const ? Object.Find(Property.Key) : nullptr;
					if (Tag && FSpellJson::DeepEqual(*Tag, *Const))
					{
						RepairStruct(Object, *Definition, Path);
						return;
					}
				}
			}
		}

		const FSpellData& Data;
		TArray<FSpellRepair>& Repairs;
	};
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
		FRepairer(*Data, Result.Repairs).RepairStruct(*Program, *Data->Schema, TEXT("$"));
	}

	const FSpellValidation Validation = ValidateProgram(Program);
	Result.bValid = Validation.bValid;
	Result.Issues = Validation.Issues;
	return Result;
}
