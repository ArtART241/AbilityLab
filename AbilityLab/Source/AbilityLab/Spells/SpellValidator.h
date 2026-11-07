#pragma once

#include "CoreMinimal.h"
#include "SpellJson.h"

/**
 *  The files in Content/SpellData, written by python -m harness.export_game. The language lives
 *  in harness/dsl/vocab.py alone: ranges, words and defaults come from the generated schema.
 */
struct FSpellData
{
	/** The schema as written, sent to the server unchanged for constrained decoding. */
	FString SchemaText;
	TSharedPtr<FSpellJson> Schema;
	/** Static prompt messages, sampling, entity budget. */
	TSharedPtr<FSpellJson> Runtime;

	const FSpellJson* Definition(const FString& Name) const;

	/** Loaded once. nullptr, with the reason in the log, if the files are missing or broken. */
	static const FSpellData* Get();
	static FString Directory();
};

/** One problem with a program; rule and path are the same as in the Python validator. */
struct FSpellIssue
{
	FString Level;
	FString Rule;
	FString Path;
	FString Message;
};

struct FSpellRepair
{
	FString Kind;
	FString Path;
	FString Detail;
};

/** harness/dsl/validate.py: ValidationResult */
struct FSpellValidation
{
	bool bValid = false;
	/** The first failing level: L0, L1 or L2. Empty if valid. */
	FString FailedLevel;
	TArray<FSpellIssue> Issues;
	/** The parsed program, if L0 passed. */
	TSharedPtr<FSpellJson> Program;
};

/** harness/dsl/salvage.py: SalvageResult */
struct FSpellSalvage
{
	bool bValid = false;
	TArray<FSpellRepair> Repairs;
	TArray<FSpellIssue> Issues;
	/** The repaired program, if an object was found. */
	TSharedPtr<FSpellJson> Program;
};

/**
 *  The validator of the game, a port of harness/dsl (spec §7.1). Same levels, same rule ids, same
 *  paths; the automation test AbilityLab.Spell.Validator.Parity compares it with the Python
 *  validator on data/validator_parity.jsonl. A change to the rules goes in both places.
 */
namespace SpellValidator
{
	/** fence.py: the inside of one code fence around the whole text. False if there is no such fence. */
	bool SplitFence(const FString& Text, FString& OutBody);

	/** validate.py: raw text through L0, L1 and L2. */
	FSpellValidation Validate(const FString& Text);

	/** validate.py: a parsed program through L1 and L2. */
	FSpellValidation ValidateProgram(const TSharedPtr<FSpellJson>& Program);

	/** salvage.py: L3. Always starts from the raw text. */
	FSpellSalvage Salvage(const FString& Text);

	/** SpellValidatorSchema.cpp: L1, validate.py's _schema_issues. */
	void AddSchemaIssues(const FSpellJson& Program, const FSpellData& Data, TArray<FSpellIssue>& Out);

	/** SpellValidatorSemantic.cpp: L2, semantic.py. The program must have passed L1. */
	void AddSemanticIssues(const FSpellJson& Program, const FSpellData& Data, TArray<FSpellIssue>& Out);
}
