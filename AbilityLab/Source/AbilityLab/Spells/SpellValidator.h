#pragma once

#include "CoreMinimal.h"
#include "SpellJson.h"

/**
 *  The files in Content/SpellData, written by python -m harness.export_game. The language lives
 *  in harness/dsl/vocab.py alone: ranges, words and defaults come from the generated schema.
 */
struct FSpellData
{
	/** The schema as written, for L1. */
	FString SchemaText;
	/** The grammar without whitespace (spell.gbnf), sent to the server for constrained decoding (decided 08.11.2026). */
	FString GrammarText;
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

/** cap.py: Capped. A number outside its range, set to the nearest limit before L1. */
struct FSpellCapped
{
	FString Path;
	double Original = 0.0;
	double Capped = 0.0;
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
	/** The parsed program, if L0 passed, with its numbers capped. */
	TSharedPtr<FSpellJson> Program;
	/** Numbers that were out of range (decision 6, Artem 07.11.2026). */
	TArray<FSpellCapped> Capped;
	/** semantic.py: potential_bodies. How many bodies the spell can create at most; -1 if L1 failed. Reported, not judged (v0.3.1). */
	int64 PotentialBodies = -1;
};

/** harness/dsl/salvage.py: SalvageResult */
struct FSpellSalvage
{
	bool bValid = false;
	TArray<FSpellRepair> Repairs;
	TArray<FSpellIssue> Issues;
	/** The repaired program with its numbers capped, if an object was found. */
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

	/** validate.py: a parsed program through capping, L1 and L2. Caps its numbers in place. */
	FSpellValidation ValidateProgram(const TSharedPtr<FSpellJson>& Program);

	/** salvage.py: L3. Always starts from the raw text. */
	FSpellSalvage Salvage(const FString& Text);

	/** SpellValidatorWalk.cpp, schema_walk.py: a schema with its $ref followed. */
	const FSpellJson& Resolve(const FSpellJson& Schema, const FSpellData& Data);

	/** schema_walk.py: does the value mean this branch of a oneOf? */
	bool Means(const FSpellJson& Branch, const FSpellJson& Value, const FSpellData& Data);

	/** schema_walk.py: the branch of a oneOf the value means, resolved; nullptr if none. */
	const FSpellJson* MeantBranch(const FSpellJson& OneOf, const FSpellJson& Value, const FSpellData& Data);

	/** SpellValidatorWalk.cpp, cap.py: caps out-of-range numbers in place. */
	void CapNumbers(FSpellJson& Program, const FSpellData& Data, TArray<FSpellCapped>& Out);

	/** SpellValidatorSchema.cpp: L1, validate.py's _schema_issues. */
	void AddSchemaIssues(const FSpellJson& Program, const FSpellData& Data, TArray<FSpellIssue>& Out);

	/** SpellValidatorSemantic.cpp: L2, semantic.py. The program must have passed L1. */
	void AddSemanticIssues(const FSpellJson& Program, const FSpellData& Data, TArray<FSpellIssue>& Out);

	/** semantic.py: potential_bodies. Upper bound of the bodies a body creates, itself included. Needs a schema-valid body. */
	int64 PotentialBodies(const FSpellJson& Body);
}
