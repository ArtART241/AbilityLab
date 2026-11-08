// L1: does a program conform to the generated schema?
//
// The Python validator uses the jsonschema package (4.26, Draft 2020-12), so this file does three
// things the same way, because they decide which rule and path get reported:
//   Evaluate         the keywords the schema uses, in the schema's order
//   MaxByRelevance   max(errors, key=jsonschema.exceptions.relevance)
//   MostSpecific     validate.py's _most_specific and _unknown_variant

#include "Internationalization/Regex.h"
#include "SpellValidator.h"

namespace
{
	struct FPathStep
	{
		FString Key;
		int32 Index = INDEX_NONE;

		bool IsIndex() const { return Index != INDEX_NONE; }
	};
	using FPath = TArray<FPathStep>;

	struct FSchemaError
	{
		FString Keyword;
		FString Message;
		/** Relative to the error it belongs to in Context, or to the program at the top level. */
		FPath Path;
		const FSpellJson* Instance = nullptr;
		/** The schema object that contains the keyword. */
		const FSpellJson* Schema = nullptr;
		const FSpellJson* KeywordValue = nullptr;
		/** oneOf: the errors of every branch. */
		TArray<FSchemaError> Context;
		/** In a oneOf's context: which branch this error comes from. */
		int32 Branch = INDEX_NONE;
	};

	/** Python compares lists element by element, then by length. */
	int32 ComparePaths(const FPath& A, const FPath& B)
	{
		for (int32 Index = 0; Index < A.Num() && Index < B.Num(); ++Index)
		{
			const int32 Result = A[Index].IsIndex()
				? A[Index].Index - B[Index].Index
				: A[Index].Key.Compare(B[Index].Key, ESearchCase::CaseSensitive);
			if (Result != 0)
			{
				return Result;
			}
		}
		return A.Num() - B.Num();
	}

	FString PathText(const FPath& Path)
	{
		FString Text = TEXT("$");
		for (const FPathStep& Step : Path)
		{
			Text += Step.IsIndex() ? FString::Printf(TEXT("[%d]"), Step.Index) : TEXT(".") + Step.Key;
		}
		return Text;
	}

	bool IsWhole(double Number)
	{
		return FMath::IsFinite(Number) && Number == FMath::FloorToDouble(Number);
	}

	bool IsType(const FSpellJson& Instance, const FString& Type)
	{
		if (Type == TEXT("object")) { return Instance.IsObject(); }
		if (Type == TEXT("array")) { return Instance.IsArray(); }
		if (Type == TEXT("string")) { return Instance.IsString(); }
		if (Type == TEXT("number")) { return Instance.IsNumber(); }
		if (Type == TEXT("boolean")) { return Instance.Type == FSpellJson::EType::Bool; }
		if (Type == TEXT("null")) { return Instance.Type == FSpellJson::EType::Null; }
		if (Type == TEXT("integer")) { return Instance.IsNumber() && IsWhole(Instance.Number); } // 2.0 counts, as in Draft 2020-12
		return false;
	}

	/** Python counts characters, FString counts UTF-16 units: an emoji is one, not two. */
	int32 CharacterCount(const FString& Text)
	{
		const auto IsHigh = [](TCHAR Char) { return Char >= 0xD800 && Char <= 0xDBFF; };
		const auto IsLow = [](TCHAR Char) { return Char >= 0xDC00 && Char <= 0xDFFF; };
		int32 Count = 0;
		for (int32 Index = 0; Index < Text.Len(); ++Index)
		{
			if (IsHigh(Text[Index]) && Index + 1 < Text.Len() && IsLow(Text[Index + 1]))
			{
				++Index;
			}
			++Count;
		}
		return Count;
	}

	class FEvaluator
	{
	public:
		explicit FEvaluator(const FSpellData& InData)
			: Data(InData)
		{
		}

		const FSpellJson* Resolve(const FSpellJson& Ref) const
		{
			FString Name = Ref.String;
			Name.RemoveFromStart(TEXT("#/$defs/"));
			return Data.Definition(Name);
		}

		/** All errors of an instance against a schema, in the order of the schema's keywords. */
		void Evaluate(const FSpellJson& Instance, const FSpellJson& Schema, TArray<FSchemaError>& Out) const
		{
			for (const TPair<FString, TSharedPtr<FSpellJson>>& Keyword : Schema.Fields)
			{
				EvaluateKeyword(Keyword.Key, *Keyword.Value, Instance, Schema, Out);
			}
		}

		bool IsValid(const FSpellJson& Instance, const FSpellJson& Schema) const
		{
			TArray<FSchemaError> Errors;
			Evaluate(Instance, Schema, Errors);
			return Errors.IsEmpty();
		}

	private:
		void EvaluateKeyword(const FString& Keyword, const FSpellJson& Value, const FSpellJson& Instance, const FSpellJson& Schema, TArray<FSchemaError>& Out) const
		{
			const auto AddError = [&](const FString& Message) -> FSchemaError&
			{
				FSchemaError& Error = Out.AddDefaulted_GetRef();
				Error.Keyword = Keyword;
				Error.Message = Message;
				Error.Instance = &Instance;
				Error.Schema = &Schema;
				Error.KeywordValue = &Value;
				return Error;
			};

			if (Keyword == TEXT("$ref"))
			{
				if (const FSpellJson* Target = Resolve(Value))
				{
					Evaluate(Instance, *Target, Out);
				}
			}
			else if (Keyword == TEXT("type"))
			{
				if (!IsType(Instance, Value.String))
				{
					AddError(FString::Printf(TEXT("not of type '%s'"), *Value.String));
				}
			}
			else if (Keyword == TEXT("properties"))
			{
				if (Instance.IsObject())
				{
					for (const TPair<FString, TSharedPtr<FSpellJson>>& Property : Value.Fields)
					{
						if (const FSpellJson* Child = Instance.Find(Property.Key))
						{
							TArray<FSchemaError> Errors;
							Evaluate(*Child, *Property.Value, Errors);
							FPathStep Step;
							Step.Key = Property.Key;
							for (FSchemaError& Error : Errors)
							{
								Error.Path.Insert(Step, 0);
								Out.Add(MoveTemp(Error));
							}
						}
					}
				}
			}
			else if (Keyword == TEXT("required"))
			{
				if (Instance.IsObject())
				{
					for (const TSharedPtr<FSpellJson>& Name : Value.Items)
					{
						if (!Instance.Has(Name->String))
						{
							AddError(FString::Printf(TEXT("'%s' is a required property"), *Name->String));
						}
					}
				}
			}
			else if (Keyword == TEXT("additionalProperties"))
			{
				const FSpellJson* Properties = Schema.Find(TEXT("properties"));
				if (Instance.IsObject() && Value.Type == FSpellJson::EType::Bool && !Value.Bool)
				{
					TArray<FString> Extras;
					for (const TPair<FString, TSharedPtr<FSpellJson>>& Field : Instance.Fields)
					{
						if (!Properties || !Properties->Has(Field.Key))
						{
							Extras.Add(TEXT("'") + Field.Key + TEXT("'"));
						}
					}
					if (!Extras.IsEmpty())
					{
						AddError(FString::Printf(TEXT("Additional properties are not allowed (%s)"), *FString::Join(Extras, TEXT(", "))));
					}
				}
			}
			else if (Keyword == TEXT("items"))
			{
				if (Instance.IsArray())
				{
					for (int32 Index = 0; Index < Instance.Items.Num(); ++Index)
					{
						TArray<FSchemaError> Errors;
						Evaluate(*Instance.Items[Index], Value, Errors);
						for (FSchemaError& Error : Errors)
						{
							FPathStep Step;
							Step.Index = Index;
							Error.Path.Insert(Step, 0);
							Out.Add(MoveTemp(Error));
						}
					}
				}
			}
			else if (Keyword == TEXT("minItems"))
			{
				if (Instance.IsArray() && Instance.Items.Num() < Value.Number)
				{
					AddError(TEXT("the list is too short"));
				}
			}
			else if (Keyword == TEXT("maxItems"))
			{
				if (Instance.IsArray() && Instance.Items.Num() > Value.Number)
				{
					AddError(TEXT("the list is too long"));
				}
			}
			else if (Keyword == TEXT("uniqueItems"))
			{
				if (Instance.IsArray() && Value.Bool)
				{
					bool bRepeated = false;
					for (int32 A = 0; A < Instance.Items.Num() && !bRepeated; ++A)
					{
						for (int32 B = A + 1; B < Instance.Items.Num() && !bRepeated; ++B)
						{
							bRepeated = FSpellJson::DeepEqual(*Instance.Items[A], *Instance.Items[B]);
						}
					}
					if (bRepeated)
					{
						AddError(TEXT("the list has repeated items"));
					}
				}
			}
			else if (Keyword == TEXT("minimum"))
			{
				if (Instance.IsNumber() && Instance.Number < Value.Number)
				{
					AddError(FString::Printf(TEXT("%g is less than the minimum of %g"), Instance.Number, Value.Number));
				}
			}
			else if (Keyword == TEXT("maximum"))
			{
				if (Instance.IsNumber() && Instance.Number > Value.Number)
				{
					AddError(FString::Printf(TEXT("%g is greater than the maximum of %g"), Instance.Number, Value.Number));
				}
			}
			else if (Keyword == TEXT("minLength"))
			{
				if (Instance.IsString() && CharacterCount(Instance.String) < Value.Number)
				{
					AddError(TEXT("the text is too short"));
				}
			}
			else if (Keyword == TEXT("maxLength"))
			{
				if (Instance.IsString() && CharacterCount(Instance.String) > Value.Number)
				{
					AddError(TEXT("the text is too long"));
				}
			}
			else if (Keyword == TEXT("pattern"))
			{
				if (Instance.IsString())
				{
					const FRegexPattern Pattern(Value.String);
					FRegexMatcher Matcher(Pattern, Instance.String);
					if (!Matcher.FindNext())
					{
						AddError(FString::Printf(TEXT("'%s' does not match '%s'"), *Instance.String, *Value.String));
					}
				}
			}
			else if (Keyword == TEXT("enum"))
			{
				const bool bListed = Value.Items.ContainsByPredicate([&Instance](const TSharedPtr<FSpellJson>& Item)
				{
					return FSpellJson::DeepEqual(Instance, *Item);
				});
				if (!bListed)
				{
					AddError(TEXT("not one of the allowed words"));
				}
			}
			else if (Keyword == TEXT("const"))
			{
				if (!FSpellJson::DeepEqual(Instance, Value))
				{
					AddError(FString::Printf(TEXT("'%s' was expected"), *Value.String));
				}
			}
			else if (Keyword == TEXT("oneOf"))
			{
				EvaluateOneOf(Value, Instance, AddError);
			}
			// everything else ($schema, title, description, default, $defs) doesn't validate
		}

		template <typename FAddError>
		void EvaluateOneOf(const FSpellJson& Branches, const FSpellJson& Instance, const FAddError& AddError) const
		{
			TArray<FSchemaError> Context;
			int32 FirstValid = INDEX_NONE;
			for (int32 Index = 0; Index < Branches.Items.Num(); ++Index)
			{
				TArray<FSchemaError> Errors;
				Evaluate(Instance, *Branches.Items[Index], Errors);
				if (Errors.IsEmpty())
				{
					FirstValid = Index;
					break;
				}
				for (FSchemaError& Error : Errors)
				{
					Error.Branch = Index;
					Context.Add(MoveTemp(Error));
				}
			}
			if (FirstValid == INDEX_NONE)
			{
				AddError(TEXT("not valid under any of the given schemas")).Context = MoveTemp(Context);
				return;
			}
			for (int32 Index = FirstValid + 1; Index < Branches.Items.Num(); ++Index)
			{
				if (IsValid(Instance, *Branches.Items[Index]))
				{
					AddError(TEXT("valid under more than one of the given schemas"));
					return;
				}
			}
		}

		const FSpellData& Data;
	};

	// --- jsonschema.exceptions.relevance --------------------------------------------------

	bool MatchesType(const FSchemaError& Error)
	{
		const FSpellJson* Type = Error.Schema->Find(TEXT("type"));
		return Type && IsType(*Error.Instance, Type->String);
	}

	/** by_relevance: <0 if A is less relevant than B. */
	int32 CompareRelevance(const FSchemaError& A, const FSchemaError& B)
	{
		if (A.Path.Num() != B.Path.Num())
		{
			return B.Path.Num() - A.Path.Num(); // -len(path)
		}
		if (const int32 Result = ComparePaths(A.Path, B.Path))
		{
			return Result;
		}
		const auto NotWeak = [](const FSchemaError& Error) { return Error.Keyword != TEXT("oneOf") && Error.Keyword != TEXT("anyOf") ? 1 : 0; };
		if (const int32 Result = NotWeak(A) - NotWeak(B))
		{
			return Result;
		}
		// `not matches type`: an error whose instance has the wrong type counts as more relevant
		return (MatchesType(A) ? 0 : 1) - (MatchesType(B) ? 0 : 1);
	}

	/** max(errors, key=relevance): the most relevant error, without descending into a oneOf's context. */
	const FSchemaError* MaxByRelevance(const TArray<const FSchemaError*>& Errors)
	{
		const FSchemaError* Best = nullptr;
		for (const FSchemaError* Error : Errors)
		{
			if (!Best || CompareRelevance(*Error, *Best) > 0)
			{
				Best = Error; // max() keeps the first of equals
			}
		}
		return Best;
	}

	// --- validate.py ----------------------------------------------------------------------

	/** schema_walk.py's discriminators, flattened over all branches: (key, allowed value), or (key, nullptr) for wrappers. */
	struct FBranchKey
	{
		FString Key;
		const FSpellJson* Value = nullptr;
	};

	TArray<FBranchKey> BranchKeys(const FSpellJson& Branches, const FSpellData& Data)
	{
		TArray<FBranchKey> Keys;
		for (const TSharedPtr<FSpellJson>& BranchSchema : Branches.Items)
		{
			const FSpellJson& Branch = SpellValidator::Resolve(*BranchSchema, Data);
			const FSpellJson* Properties = Branch.Find(TEXT("properties"));
			const FSpellJson* Required = Branch.Find(TEXT("required"));
			bool bFound = false;
			for (int32 Index = 0; Properties && Index < Properties->Fields.Num(); ++Index)
			{
				if (const FSpellJson* Const = SpellValidator::Resolve(*Properties->Fields[Index].Value, Data).Find(TEXT("const")))
				{
					Keys.Add({ Properties->Fields[Index].Key, Const });
					bFound = true;
				}
			}
			bool bFoundEnum = false;
			for (int32 Index = 0; !bFound && Required && Properties && Index < Required->Items.Num(); ++Index)
			{
				const FString& Key = Required->Items[Index]->String;
				const FSpellJson* Property = Properties->Find(Key);
				const FSpellJson* Enum = Property ? SpellValidator::Resolve(*Property, Data).Find(TEXT("enum")) : nullptr;
				if (Enum)
				{
					for (const TSharedPtr<FSpellJson>& Item : Enum->Items)
					{
						Keys.Add({ Key, Item.Get() });
					}
					bFoundEnum = true;
				}
			}
			bFound = bFound || bFoundEnum;
			if (!bFound && Required && !Required->Items.IsEmpty())
			{
				Keys.Add({ Required->Items[0]->String, nullptr });
			}
		}
		return Keys;
	}

	FSpellIssue UnknownVariant(const FSchemaError& Error, const FPath& Path, const FSpellData& Data)
	{
		const FSpellJson& Instance = *Error.Instance;
		const FString Where = PathText(Path);
		const TArray<FBranchKey> Keys = BranchKeys(*Error.KeywordValue, Data);

		const bool bHasSpawnBranch = Keys.ContainsByPredicate([](const FBranchKey& Key) { return !Key.Value && Key.Key == TEXT("spawn"); });
		const bool bIsAction = Keys.ContainsByPredicate([](const FBranchKey& Key) { return Key.Key == TEXT("effect"); });
		if (Instance.Has(TEXT("spawn")) && !bHasSpawnBranch && bIsAction)
		{
			// the deepest level has no spawn; a self body has none at all (and no kill)
			const bool bHasKill = Keys.ContainsByPredicate([](const FBranchKey& Key)
			{
				return Key.Key == TEXT("effect") && Key.Value && Key.Value->IsString() && Key.Value->String == TEXT("kill");
			});
			if (bHasKill)
			{
				return { TEXT("L1"), TEXT("max_depth"), Where + TEXT(".spawn"), TEXT("spawn is not allowed here: the maximum nesting depth is reached") };
			}
			return { TEXT("L1"), TEXT("unknown_variant"), Where + TEXT(".spawn"), TEXT("a self body can't spawn anything") };
		}

		TArray<FString> Tags; // in order of first appearance, as Python's dict
		for (const FBranchKey& Key : Keys)
		{
			if (Key.Value)
			{
				Tags.AddUnique(Key.Key);
			}
		}
		for (const FString& Tag : Tags)
		{
			if (Instance.Has(Tag))
			{
				return { TEXT("L1"), TEXT("unknown_variant"), Where + TEXT(".") + Tag, FString::Printf(TEXT("%s isn't possible here"), *Tag) };
			}
		}
		return { TEXT("L1"), TEXT("unknown_variant"), Where, TEXT("expected an object with one of the known keys") };
	}

	/** For oneOf failures, the error from the variant the program meant. */
	FSpellIssue MostSpecific(const FSchemaError* Error, FPath Base, const FSpellData& Data)
	{
		while (Error->Keyword == TEXT("oneOf") && !Error->Context.IsEmpty())
		{
			FPath Path = Base;
			Path.Append(Error->Path);
			if (!Error->Instance->IsObject())
			{
				return { TEXT("L1"), TEXT("type"), PathText(Path), TEXT("not an object") };
			}

			int32 Meant = INDEX_NONE;
			const TArray<TSharedPtr<FSpellJson>>& Branches = Error->KeywordValue->Items;
			for (int32 Index = 0; Index < Branches.Num() && Meant == INDEX_NONE; ++Index)
			{
				if (SpellValidator::Means(*Branches[Index], *Error->Instance, Data))
				{
					Meant = Index;
				}
			}
			TArray<const FSchemaError*> BranchErrors;
			for (const FSchemaError& Sub : Error->Context)
			{
				if (Sub.Branch == Meant)
				{
					BranchErrors.Add(&Sub);
				}
			}
			if (Meant == INDEX_NONE || BranchErrors.IsEmpty())
			{
				return UnknownVariant(*Error, Path, Data);
			}
			Base = MoveTemp(Path);
			// not best_match: it descends into nested oneOfs on its own and may pick the wrong branch there
			Error = MaxByRelevance(BranchErrors);
		}
		FPath Path = Base;
		Path.Append(Error->Path);
		return { TEXT("L1"), Error->Keyword, PathText(Path), Error->Message };
	}
}

void SpellValidator::AddSchemaIssues(const FSpellJson& Program, const FSpellData& Data, TArray<FSpellIssue>& Out)
{
	const FEvaluator Evaluator(Data);
	TArray<FSchemaError> Errors;
	Evaluator.Evaluate(Program, *Data.Schema, Errors);

	Errors.StableSort([](const FSchemaError& A, const FSchemaError& B) { return ComparePaths(A.Path, B.Path) < 0; });
	for (const FSchemaError& Error : Errors)
	{
		Out.Add(MostSpecific(&Error, FPath(), Data));
	}
}
