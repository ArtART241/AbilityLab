#include "SpellJson.h"

#include "Dom/JsonObject.h"
#include "Dom/JsonValue.h"
#include "Misc/Parse.h"

namespace
{
	/** Deeper than any valid program by far; only protects the stack from text like [[[[[[... */
	constexpr int32 MaxNesting = 64;

	class FParser
	{
	public:
		FParser(const FString& Text, int32 Start)
			: Chars(*Text), Length(Text.Len()), Index(Start)
		{
		}

		TSharedPtr<FSpellJson> ParseValue(int32 Depth)
		{
			if (Depth > MaxNesting)
			{
				return Fail(TEXT("nested too deeply"));
			}
			if (Index >= Length)
			{
				return Fail(TEXT("Expecting value"));
			}
			const TCHAR First = Chars[Index];
			if (First == TEXT('{'))
			{
				return ParseObject(Depth);
			}
			if (First == TEXT('['))
			{
				return ParseArray(Depth);
			}
			if (First == TEXT('"'))
			{
				TSharedPtr<FSpellJson> Value = MakeShared<FSpellJson>();
				Value->Type = FSpellJson::EType::String;
				return ParseString(Value->String) ? Value : nullptr;
			}
			if (First == TEXT('-') || FChar::IsDigit(First))
			{
				return ParseNumber();
			}
			if (Literal(TEXT("true"), 4))
			{
				TSharedPtr<FSpellJson> Value = MakeShared<FSpellJson>();
				Value->Type = FSpellJson::EType::Bool;
				Value->Bool = true;
				return Value;
			}
			if (Literal(TEXT("false"), 5))
			{
				TSharedPtr<FSpellJson> Value = MakeShared<FSpellJson>();
				Value->Type = FSpellJson::EType::Bool;
				return Value;
			}
			if (Literal(TEXT("null"), 4))
			{
				return MakeShared<FSpellJson>();
			}
			return Fail(TEXT("Expecting value"));
		}

		void SkipWhitespace()
		{
			while (Index < Length && (Chars[Index] == TEXT(' ') || Chars[Index] == TEXT('\t') || Chars[Index] == TEXT('\n') || Chars[Index] == TEXT('\r')))
			{
				++Index;
			}
		}

		bool AtEnd() const { return Index >= Length; }
		int32 Position() const { return Index; }
		const FString& Error() const { return ErrorText; }

		TSharedPtr<FSpellJson> Fail(const TCHAR* Message)
		{
			if (ErrorText.IsEmpty())
			{
				ErrorText = FString::Printf(TEXT("%s (character %d)"), Message, Index);
			}
			return nullptr;
		}

	private:
		bool Literal(const TCHAR* Word, int32 WordLength)
		{
			if (Index + WordLength <= Length && FCString::Strncmp(Chars + Index, Word, WordLength) == 0)
			{
				Index += WordLength;
				return true;
			}
			return false;
		}

		TSharedPtr<FSpellJson> ParseObject(int32 Depth)
		{
			TSharedPtr<FSpellJson> Object = MakeShared<FSpellJson>();
			Object->Type = FSpellJson::EType::Object;
			++Index; // {
			SkipWhitespace();
			if (Index < Length && Chars[Index] == TEXT('}'))
			{
				++Index;
				return Object;
			}
			while (true)
			{
				if (Index >= Length || Chars[Index] != TEXT('"'))
				{
					return Fail(TEXT("Expecting property name enclosed in double quotes"));
				}
				FString Key;
				if (!ParseString(Key))
				{
					return nullptr;
				}
				SkipWhitespace();
				if (Index >= Length || Chars[Index] != TEXT(':'))
				{
					return Fail(TEXT("Expecting ':' delimiter"));
				}
				++Index;
				SkipWhitespace();
				const TSharedPtr<FSpellJson> Value = ParseValue(Depth + 1);
				if (!Value)
				{
					return nullptr;
				}
				if (FSpellJson* Existing = Object->Find(Key))
				{
					*Existing = *Value;
				}
				else
				{
					Object->Fields.Emplace(Key, Value);
				}
				SkipWhitespace();
				if (Index < Length && Chars[Index] == TEXT('}'))
				{
					++Index;
					return Object;
				}
				if (Index >= Length || Chars[Index] != TEXT(','))
				{
					return Fail(TEXT("Expecting ',' delimiter"));
				}
				++Index;
				SkipWhitespace();
			}
		}

		TSharedPtr<FSpellJson> ParseArray(int32 Depth)
		{
			TSharedPtr<FSpellJson> Array = MakeShared<FSpellJson>();
			Array->Type = FSpellJson::EType::Array;
			++Index; // [
			SkipWhitespace();
			if (Index < Length && Chars[Index] == TEXT(']'))
			{
				++Index;
				return Array;
			}
			while (true)
			{
				const TSharedPtr<FSpellJson> Value = ParseValue(Depth + 1);
				if (!Value)
				{
					return nullptr;
				}
				Array->Items.Add(Value);
				SkipWhitespace();
				if (Index < Length && Chars[Index] == TEXT(']'))
				{
					++Index;
					return Array;
				}
				if (Index >= Length || Chars[Index] != TEXT(','))
				{
					return Fail(TEXT("Expecting ',' delimiter"));
				}
				++Index;
				SkipWhitespace();
			}
		}

		bool ParseString(FString& Out)
		{
			++Index; // opening quote
			while (true)
			{
				if (Index >= Length)
				{
					Fail(TEXT("Unterminated string"));
					return false;
				}
				const TCHAR Char = Chars[Index++];
				if (Char == TEXT('"'))
				{
					return true;
				}
				if (Char < 0x20)
				{
					Fail(TEXT("Invalid control character"));
					return false;
				}
				if (Char != TEXT('\\'))
				{
					Out.AppendChar(Char);
					continue;
				}
				if (Index >= Length)
				{
					Fail(TEXT("Unterminated string"));
					return false;
				}
				const TCHAR Escape = Chars[Index++];
				switch (Escape)
				{
				case TEXT('"'): Out.AppendChar(TEXT('"')); break;
				case TEXT('\\'): Out.AppendChar(TEXT('\\')); break;
				case TEXT('/'): Out.AppendChar(TEXT('/')); break;
				case TEXT('b'): Out.AppendChar(TEXT('\b')); break;
				case TEXT('f'): Out.AppendChar(TEXT('\f')); break;
				case TEXT('n'): Out.AppendChar(TEXT('\n')); break;
				case TEXT('r'): Out.AppendChar(TEXT('\r')); break;
				case TEXT('t'): Out.AppendChar(TEXT('\t')); break;
				case TEXT('u'):
				{
					if (Index + 4 > Length)
					{
						Fail(TEXT("Invalid \\uXXXX escape"));
						return false;
					}
					uint32 Code = 0;
					for (int32 Digit = 0; Digit < 4; ++Digit)
					{
						const TCHAR Hex = Chars[Index++];
						if (!FChar::IsHexDigit(Hex))
						{
							Fail(TEXT("Invalid \\uXXXX escape"));
							return false;
						}
						Code = Code * 16 + FParse::HexDigit(Hex);
					}
					// DECISION: FString can't hold a NUL inside, so \u0000 becomes the replacement character.
					// The length stays the same, so no verdict changes.
					Out.AppendChar(Code == 0 ? static_cast<TCHAR>(0xFFFD) : static_cast<TCHAR>(Code));
					break;
				}
				default:
					Fail(TEXT("Invalid \\escape"));
					return false;
				}
			}
		}

		TSharedPtr<FSpellJson> ParseNumber()
		{
			const int32 Start = Index;
			if (Chars[Index] == TEXT('-'))
			{
				++Index;
			}
			if (Index >= Length || !FChar::IsDigit(Chars[Index]))
			{
				Index = Start;
				return Fail(TEXT("Expecting value")); // also -Infinity
			}
			if (Chars[Index] == TEXT('0'))
			{
				++Index; // 01 is 0 followed by something else, as in Python
			}
			else
			{
				SkipDigits();
			}
			if (Index + 1 < Length && Chars[Index] == TEXT('.') && FChar::IsDigit(Chars[Index + 1]))
			{
				++Index;
				SkipDigits();
			}
			if (Index < Length && (Chars[Index] == TEXT('e') || Chars[Index] == TEXT('E')))
			{
				int32 Exponent = Index + 1;
				if (Exponent < Length && (Chars[Exponent] == TEXT('+') || Chars[Exponent] == TEXT('-')))
				{
					++Exponent;
				}
				if (Exponent < Length && FChar::IsDigit(Chars[Exponent]))
				{
					Index = Exponent;
					SkipDigits();
				}
			}
			TSharedPtr<FSpellJson> Value = MakeShared<FSpellJson>();
			Value->Type = FSpellJson::EType::Number;
			Value->Number = FCString::Atod(*FString(FStringView(Chars + Start, Index - Start)));
			return Value;
		}

		void SkipDigits()
		{
			while (Index < Length && FChar::IsDigit(Chars[Index]))
			{
				++Index;
			}
		}

		const TCHAR* Chars;
		int32 Length;
		int32 Index;
		FString ErrorText;
	};

	TSharedPtr<FJsonValue> ToJsonValue(const FSpellJson& Value)
	{
		switch (Value.Type)
		{
		case FSpellJson::EType::Bool:
			return MakeShared<FJsonValueBoolean>(Value.Bool);
		case FSpellJson::EType::Number:
			return MakeShared<FJsonValueNumber>(Value.Number);
		case FSpellJson::EType::String:
			return MakeShared<FJsonValueString>(Value.String);
		case FSpellJson::EType::Array:
		{
			TArray<TSharedPtr<FJsonValue>> Items;
			for (const TSharedPtr<FSpellJson>& Item : Value.Items)
			{
				Items.Add(ToJsonValue(*Item));
			}
			return MakeShared<FJsonValueArray>(Items);
		}
		case FSpellJson::EType::Object:
			return MakeShared<FJsonValueObject>(Value.ToJsonObject());
		default:
			return MakeShared<FJsonValueNull>();
		}
	}
}

const FSpellJson* FSpellJson::Find(const FString& Key) const
{
	for (const TPair<FString, TSharedPtr<FSpellJson>>& Field : Fields)
	{
		if (Field.Key.Equals(Key, ESearchCase::CaseSensitive))
		{
			return Field.Value.Get();
		}
	}
	return nullptr;
}

FSpellJson* FSpellJson::Find(const FString& Key)
{
	return const_cast<FSpellJson*>(const_cast<const FSpellJson*>(this)->Find(Key));
}

void FSpellJson::Remove(const FString& Key)
{
	Fields.RemoveAll([&Key](const TPair<FString, TSharedPtr<FSpellJson>>& Field)
	{
		return Field.Key.Equals(Key, ESearchCase::CaseSensitive);
	});
}

FString FSpellJson::StringOf(const FString& Key) const
{
	const FSpellJson* Value = Find(Key);
	return Value && Value->IsString() ? Value->String : FString();
}

bool FSpellJson::IsEmptyContainer() const
{
	return (IsArray() && Items.IsEmpty()) || (IsObject() && Fields.IsEmpty());
}

bool FSpellJson::DeepEqual(const FSpellJson& A, const FSpellJson& B)
{
	if (A.Type != B.Type)
	{
		return false;
	}
	switch (A.Type)
	{
	case EType::Bool:
		return A.Bool == B.Bool;
	case EType::Number:
		return A.Number == B.Number;
	case EType::String:
		return A.String.Equals(B.String, ESearchCase::CaseSensitive);
	case EType::Array:
		if (A.Items.Num() != B.Items.Num())
		{
			return false;
		}
		for (int32 Index = 0; Index < A.Items.Num(); ++Index)
		{
			if (!DeepEqual(*A.Items[Index], *B.Items[Index]))
			{
				return false;
			}
		}
		return true;
	case EType::Object:
		if (A.Fields.Num() != B.Fields.Num())
		{
			return false;
		}
		for (const TPair<FString, TSharedPtr<FSpellJson>>& Field : A.Fields)
		{
			const FSpellJson* Other = B.Find(Field.Key);
			if (!Other || !DeepEqual(*Field.Value, *Other))
			{
				return false;
			}
		}
		return true;
	default:
		return true;
	}
}

TSharedPtr<FJsonObject> FSpellJson::ToJsonObject() const
{
	TSharedPtr<FJsonObject> Object = MakeShared<FJsonObject>();
	for (const TPair<FString, TSharedPtr<FSpellJson>>& Field : Fields)
	{
		Object->SetField(Field.Key, ToJsonValue(*Field.Value));
	}
	return Object;
}

TSharedPtr<FSpellJson> FSpellJson::Parse(const FString& Text, FString& OutError)
{
	FParser Parser(Text, 0);
	Parser.SkipWhitespace();
	TSharedPtr<FSpellJson> Value = Parser.ParseValue(0);
	if (Value)
	{
		Parser.SkipWhitespace();
		if (!Parser.AtEnd())
		{
			Parser.Fail(TEXT("Extra data"));
			Value = nullptr;
		}
	}
	OutError = Parser.Error();
	return Value;
}

TSharedPtr<FSpellJson> FSpellJson::ParsePrefix(const FString& Text, int32 Start, int32& OutEnd, FString& OutError)
{
	FParser Parser(Text, Start);
	const TSharedPtr<FSpellJson> Value = Parser.ParseValue(0);
	OutEnd = Parser.Position();
	OutError = Parser.Error();
	return Value;
}

FString FSpellJson::Quote(const FString& Text)
{
	FString Out = TEXT("\"");
	for (const TCHAR Char : Text)
	{
		switch (Char)
		{
		case TEXT('"'): Out += TEXT("\\\""); break;
		case TEXT('\\'): Out += TEXT("\\\\"); break;
		case TEXT('\n'): Out += TEXT("\\n"); break;
		case TEXT('\r'): Out += TEXT("\\r"); break;
		case TEXT('\t'): Out += TEXT("\\t"); break;
		default:
			if (Char < 0x20)
			{
				Out += FString::Printf(TEXT("\\u%04x"), static_cast<uint32>(Char));
			}
			else
			{
				Out.AppendChar(Char);
			}
		}
	}
	Out.AppendChar(TEXT('"'));
	return Out;
}
