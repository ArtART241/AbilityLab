#pragma once

#include "CoreMinimal.h"

class FJsonObject;

/**
 *  The JSON tree the validator works on.
 *
 *  DECISION: not Unreal's FJsonObject, for two reasons. Its keys are case-insensitive, so
 *  {"Name": ...} would pass as `name`, and a program is only valid if it is valid to the letter.
 *  And its reader can't say where a value ends, which L3 needs to find the first object in a
 *  text. The interpreter still gets an FJsonObject, after validation (ToJsonObject).
 *
 *  The parser accepts what Python's json module accepts, minus NaN and Infinity: those aren't
 *  JSON, and the Python validator rejects them too.
 */
struct FSpellJson
{
	enum class EType : uint8 { Null, Bool, Number, String, Array, Object };

	EType Type = EType::Null;
	bool Bool = false;
	double Number = 0.0;
	FString String;
	TArray<TSharedPtr<FSpellJson>> Items;
	/** In the order of the text. A repeated key keeps its first place and its last value, as in Python. */
	TArray<TPair<FString, TSharedPtr<FSpellJson>>> Fields;

	bool IsObject() const { return Type == EType::Object; }
	bool IsArray() const { return Type == EType::Array; }
	bool IsString() const { return Type == EType::String; }
	bool IsNumber() const { return Type == EType::Number; }

	/** The field with exactly this name, nullptr if there is none. */
	const FSpellJson* Find(const FString& Key) const;
	FSpellJson* Find(const FString& Key);
	bool Has(const FString& Key) const { return Find(Key) != nullptr; }
	void Remove(const FString& Key);

	/** The string in this field, empty if there is none. */
	FString StringOf(const FString& Key) const;

	/** True for [] and {}. */
	bool IsEmptyContainer() const;

	/** The same value, as Python's == sees it: key order doesn't matter, and a bool is no number. */
	static bool DeepEqual(const FSpellJson& A, const FSpellJson& B);

	/** Only for objects. */
	TSharedPtr<FJsonObject> ToJsonObject() const;

	/** Parses a whole text: only whitespace may surround the value. nullptr and OutError if it isn't JSON. */
	static TSharedPtr<FSpellJson> Parse(const FString& Text, FString& OutError);

	/** Parses the value that starts at Start and says where it ends; what follows doesn't matter. */
	static TSharedPtr<FSpellJson> ParsePrefix(const FString& Text, int32 Start, int32& OutEnd, FString& OutError);

	/** The text as a JSON string, with quotes. */
	static FString Quote(const FString& Text);
};
