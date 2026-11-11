#include "SpellValidator.h"

#include "AbilityLab.h"
#include "Internationalization/Regex.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"

// --- data files -------------------------------------------------------------------------

FString FSpellData::Directory()
{
	return FPaths::ConvertRelativePathToFull(FPaths::ProjectContentDir() / TEXT("SpellData"));
}

const FSpellJson* FSpellData::Definition(const FString& Name) const
{
	const FSpellJson* Definitions = Schema->Find(TEXT("$defs"));
	return Definitions ? Definitions->Find(Name) : nullptr;
}

const FSpellData* FSpellData::Get()
{
	static const TUniquePtr<FSpellData> Loaded = []() -> TUniquePtr<FSpellData>
	{
		const FString Dir = Directory();
		TUniquePtr<FSpellData> Data = MakeUnique<FSpellData>();
		FString RuntimeText;
		if (!FFileHelper::LoadFileToString(Data->SchemaText, *(Dir / TEXT("spell.schema.json")))
			|| !FFileHelper::LoadFileToString(Data->GrammarText, *(Dir / TEXT("spell.gbnf")))
			|| !FFileHelper::LoadFileToString(RuntimeText, *(Dir / TEXT("runtime.json"))))
		{
			UE_LOG(LogAbilityLab, Error, TEXT("[Spell] no spell.schema.json, spell.gbnf or runtime.json in %s (python -m harness.export_game writes them)"), *Dir);
			return nullptr;
		}
		FString Error;
		Data->Schema = FSpellJson::Parse(Data->SchemaText, Error);
		Data->Runtime = FSpellJson::Parse(RuntimeText, Error);
		if (!Data->Schema || !Data->Runtime)
		{
			UE_LOG(LogAbilityLab, Error, TEXT("[Spell] broken data file in %s: %s"), *Dir, *Error);
			return nullptr;
		}
		return Data;
	}();
	return Loaded.Get();
}

// --- fence.py ---------------------------------------------------------------------------

bool SpellValidator::SplitFence(const FString& Text, FString& OutBody)
{
	static const FRegexPattern Fence(TEXT("(?s)\\A\\s*```[A-Za-z]*[ \\t]*\\r?\\n(.*?)\\r?\\n?[ \\t]*```\\s*\\Z"));
	FRegexMatcher Matcher(Fence, Text);
	if (!Matcher.FindNext())
	{
		return false;
	}
	const FString Body = Matcher.GetCaptureGroup(1);
	if (Body.Contains(TEXT("```"), ESearchCase::CaseSensitive))
	{
		return false;
	}
	OutBody = Body;
	return true;
}

// --- validate.py ------------------------------------------------------------------------

FSpellValidation SpellValidator::Validate(const FString& Text)
{
	FString Error;
	const TSharedPtr<FSpellJson> Program = FSpellJson::Parse(Text, Error);
	if (!Program)
	{
		FSpellValidation Result;
		Result.FailedLevel = TEXT("L0");
		Result.Issues.Add({ TEXT("L0"), TEXT("json_syntax"), TEXT("$"), Error });
		return Result;
	}
	return ValidateProgram(Program);
}

FSpellValidation SpellValidator::ValidateProgram(const TSharedPtr<FSpellJson>& Program)
{
	FSpellValidation Result;
	Result.Program = Program;

	const FSpellData* Data = FSpellData::Get();
	if (!Data)
	{
		Result.FailedLevel = TEXT("L1");
		Result.Issues.Add({ TEXT("L1"), TEXT("no_schema"), TEXT("$"), TEXT("the game's schema could not be loaded") });
		return Result;
	}

	CapNumbers(*Program, *Data, Result.Capped);
	AddSchemaIssues(*Program, *Data, Result.Issues);
	if (!Result.Issues.IsEmpty())
	{
		Result.FailedLevel = TEXT("L1");
		return Result;
	}

	Result.PotentialBodies = PotentialBodies(*Program->Find(TEXT("body")));
	AddSemanticIssues(*Program, *Data, Result.Issues);
	if (!Result.Issues.IsEmpty())
	{
		Result.FailedLevel = TEXT("L2");
		return Result;
	}

	Result.bValid = true;
	return Result;
}
