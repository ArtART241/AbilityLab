// Run headless, editor closed:
//   UnrealEditor-Cmd.exe AbilityLab.uproject -ExecCmds="Automation RunTests AbilityLab.Spell; Quit" -unattended -nullrhi -nosound -log=SpellTests.log

#include "Misc/AutomationTest.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "HAL/FileManager.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "SpellInventory.h"
#include "SpellLlmClient.h"
#include "SpellValidator.h"

namespace
{
	constexpr EAutomationTestFlags TestFlags = EAutomationTestFlags::EditorContext | EAutomationTestFlags::ClientContext | EAutomationTestFlags::ProductFilter;

	FString DataDir()
	{
		return FPaths::ConvertRelativePathToFull(FPaths::Combine(FPaths::ProjectDir(), TEXT("../data")));
	}

	FString Sorted(TArray<FString> Lines)
	{
		Lines.Sort([](const FString& A, const FString& B) { return A.Compare(B, ESearchCase::CaseSensitive) < 0; });
		return FString::Join(Lines, TEXT(", "));
	}

	FString IssueList(const TArray<FSpellIssue>& Issues)
	{
		TArray<FString> Lines;
		for (const FSpellIssue& Issue : Issues)
		{
			Lines.Add(Issue.Rule + TEXT(" ") + Issue.Path);
		}
		return Sorted(Lines);
	}

	FString RepairList(const TArray<FSpellRepair>& Repairs)
	{
		TArray<FString> Lines;
		for (const FSpellRepair& Repair : Repairs)
		{
			Lines.Add(Repair.Kind + TEXT(" ") + Repair.Path);
		}
		return Sorted(Lines);
	}

	FString CappedList(const TArray<FSpellCapped>& Capped)
	{
		TArray<FString> Lines;
		for (const FSpellCapped& Item : Capped)
		{
			Lines.Add(FString::Printf(TEXT("%s %g"), *Item.Path, Item.Capped));
		}
		return Sorted(Lines);
	}

	/** [[path, capped value], ...] from the parity file */
	FString CappedPairList(const FSpellJson& Record)
	{
		TArray<FString> Lines;
		for (const TSharedPtr<FSpellJson>& Pair : Record.Find(TEXT("capped"))->Items)
		{
			Lines.Add(FString::Printf(TEXT("%s %g"), *Pair->Items[0]->String, Pair->Items[1]->Number));
		}
		return Sorted(Lines);
	}

	/** [[rule, path], ...] from the parity file */
	FString PairList(const FSpellJson& Record, const TCHAR* Field)
	{
		TArray<FString> Lines;
		for (const TSharedPtr<FSpellJson>& Pair : Record.Find(Field)->Items)
		{
			Lines.Add(Pair->Items[0]->String + TEXT(" ") + Pair->Items[1]->String);
		}
		return Sorted(Lines);
	}
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FSpellValidatorFixturesTest, "AbilityLab.Spell.Validator.Fixtures", TestFlags)
bool FSpellValidatorFixturesTest::RunTest(const FString& Parameters)
{
	// the same fixtures and the same expectations as harness/tests/test_validate.py
	TArray<FString> Files;
	IFileManager::Get().FindFiles(Files, *(DataDir() / TEXT("fixtures/valid/*.json")), true, false);
	TestTrue(TEXT("valid fixtures exist"), Files.Num() > 0);
	for (const FString& File : Files)
	{
		FString Text;
		FFileHelper::LoadFileToString(Text, *(DataDir() / TEXT("fixtures/valid") / File));
		const FSpellValidation Result = SpellValidator::Validate(Text);
		TestTrue(File + TEXT(": ") + IssueList(Result.Issues), Result.bValid);
		TestEqual(File + TEXT(": nothing capped"), CappedList(Result.Capped), FString());
	}

	Files.Reset();
	IFileManager::Get().FindFiles(Files, *(DataDir() / TEXT("fixtures/invalid/*.json")), true, false);
	TestTrue(TEXT("invalid fixtures exist"), Files.Num() > 0);
	for (const FString& File : Files)
	{
		TArray<FString> Parts; // <level>__<rule>__<case>.json
		FPaths::GetBaseFilename(File).ParseIntoArray(Parts, TEXT("__"));
		FString Text;
		FFileHelper::LoadFileToString(Text, *(DataDir() / TEXT("fixtures/invalid") / File));
		const FSpellValidation Result = SpellValidator::Validate(Text);
		TestFalse(File, Result.bValid);
		TestEqual(File + TEXT(" level"), Result.FailedLevel, Parts[0]);
		for (const FSpellIssue& Issue : Result.Issues)
		{
			TestEqual(File + TEXT(" rule"), Issue.Rule, Parts[1]);
		}
	}
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FSpellValidatorParityTest, "AbilityLab.Spell.Validator.Parity", TestFlags)
bool FSpellValidatorParityTest::RunTest(const FString& Parameters)
{
	TArray<FString> Lines;
	if (!TestTrue(TEXT("data/validator_parity.jsonl exists"), FFileHelper::LoadFileToStringArray(Lines, *(DataDir() / TEXT("validator_parity.jsonl")))))
	{
		return false;
	}

	int32 Checked = 0;
	int32 Differences = 0;
	const auto Differs = [&](int32 Line, const TCHAR* What, const FString& Python, const FString& Cpp, const FString& Text)
	{
		if (Python.Equals(Cpp, ESearchCase::CaseSensitive))
		{
			return;
		}
		// only the first ones in full; the count is what matters after that
		if (++Differences <= 25)
		{
			AddError(FString::Printf(TEXT("line %d, %s:\n  python: %s\n  c++:    %s\n  text: %s"), Line + 1, What, *Python, *Cpp, *Text.Left(400)));
		}
	};

	for (int32 Index = 0; Index < Lines.Num(); ++Index)
	{
		FString Error;
		const TSharedPtr<FSpellJson> Record = FSpellJson::Parse(Lines[Index], Error);
		if (!TestTrue(FString::Printf(TEXT("line %d parses: %s"), Index + 1, *Error), Record.IsValid()))
		{
			return false;
		}
		const FString& Text = Record->Find(TEXT("text"))->String;

		const FSpellValidation Result = SpellValidator::Validate(Text);
		const FSpellSalvage Salvaged = SpellValidator::Salvage(Text);
		FString Body;
		const bool bFence = SpellValidator::SplitFence(Text, Body);
		const FSpellJson* Fence = Record->Find(TEXT("fence"));

		Differs(Index, TEXT("level"), Record->StringOf(TEXT("level")), Result.FailedLevel, Text);
		Differs(Index, TEXT("issues"), PairList(*Record, TEXT("issues")), IssueList(Result.Issues), Text);
		Differs(Index, TEXT("capped"), CappedPairList(*Record), CappedList(Result.Capped), Text);
		const FSpellJson* Bodies = Record->Find(TEXT("bodies"));
		Differs(Index, TEXT("bodies"), Bodies && Bodies->IsNumber() ? FString::Printf(TEXT("%lld"), static_cast<int64>(Bodies->Number)) : TEXT("-1"),
			FString::Printf(TEXT("%lld"), Result.PotentialBodies), Text);
		Differs(Index, TEXT("l3"), Record->Find(TEXT("l3"))->Bool ? TEXT("valid") : TEXT("fizzle"), Salvaged.bValid ? TEXT("valid") : TEXT("fizzle"), Text);
		Differs(Index, TEXT("l3 issues"), PairList(*Record, TEXT("l3_issues")), IssueList(Salvaged.Issues), Text);
		Differs(Index, TEXT("repairs"), PairList(*Record, TEXT("repairs")), RepairList(Salvaged.Repairs), Text);
		Differs(Index, TEXT("fence"), Fence->IsString() ? TEXT("fence: ") + Fence->String : TEXT("no fence"), bFence ? TEXT("fence: ") + Body : TEXT("no fence"), Text);
		++Checked;
	}
	AddInfo(FString::Printf(TEXT("%d texts checked, %d differences"), Checked, Differences));
	UE_LOG(LogTemp, Display, TEXT("[Spell] parity: %d texts checked, %d differences"), Checked, Differences);
	TestEqual(TEXT("differences to the Python validator"), Differences, 0);
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FSpellJsonCaseTest, "AbilityLab.Spell.Validator.CaseSensitive", TestFlags)
bool FSpellJsonCaseTest::RunTest(const FString& Parameters)
{
	// the reason the validator doesn't use FJsonObject
	const FSpellValidation Result = SpellValidator::Validate(TEXT("{\"Name\":\"a\",\"style\":{\"element\":\"fire\"},\"body\":{\"type\":\"self\"}}"));
	TestEqual(TEXT("Name is not name"), Result.FailedLevel, FString(TEXT("L1")));
	const FSpellValidation Word = SpellValidator::Validate(TEXT("{\"name\":\"a\",\"style\":{\"element\":\"FIRE\"},\"body\":{\"type\":\"self\"}}"));
	TestEqual(TEXT("FIRE is not fire"), Word.FailedLevel, FString(TEXT("L1")));
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FSpellInventoryTest, "AbilityLab.Spell.Inventory", TestFlags)
bool FSpellInventoryTest::RunTest(const FString& Parameters)
{
	FSpellInventory Inventory;
	const auto Add = [&Inventory](const TCHAR* Name, FString* Replaced = nullptr)
	{
		return Inventory.Add(Name, TEXT("description"), nullptr, Replaced);
	};

	TestNull(TEXT("empty at first"), Inventory.Get(0));
	for (int32 Slot = 0; Slot < FSpellInventory::NumSlots; ++Slot)
	{
		TestEqual(TEXT("fills the slots in order"), Add(*FString::Printf(TEXT("spell %d"), Slot)), Slot);
	}
	FString Replaced;
	TestEqual(TEXT("the sixth takes the oldest's slot"), Add(TEXT("six"), &Replaced), 0);
	TestEqual(TEXT("and says whom it replaced"), Replaced, FString(TEXT("spell 0")));
	TestEqual(TEXT("the seventh takes the next oldest's"), Add(TEXT("seven"), &Replaced), 1);
	TestEqual(TEXT("and says whom it replaced"), Replaced, FString(TEXT("spell 1")));
	TestEqual(TEXT("slot 1 holds the new spell"), Inventory.Get(0)->Name, FString(TEXT("six")));
	TestEqual(TEXT("slot 3 is untouched"), Inventory.Get(2)->Name, FString(TEXT("spell 2")));
	TestNull(TEXT("no sixth slot"), Inventory.Get(FSpellInventory::NumSlots));

	for (int32 Round = 0; Round < 3; ++Round)
	{
		Add(TEXT("more"));
	}
	TestEqual(TEXT("the oldest is still found after a full round"), Add(TEXT("next"), &Replaced), 0);
	TestEqual(TEXT("which was the sixth"), Replaced, FString(TEXT("six")));
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FSpellStreamTest, "AbilityLab.Spell.Stream", TestFlags)
bool FSpellStreamTest::RunTest(const FString& Parameters)
{
	// the same events as harness/backends/llama_server.py reads
	const FString Stream =
		TEXT("data: {\"choices\":[{\"delta\":{\"role\":\"assistant\",\"content\":null}}]}\n\n")
		TEXT("data: {\"choices\":[{\"delta\":{\"reasoning_content\":\"hmm\"}}]}\n\n")
		TEXT("data: {\"choices\":[{\"delta\":{\"content\":\"{\\\"na\"}}]}\n\n")
		TEXT("data: {\"choices\":[{\"delta\":{\"content\":\"me\\\"\"},\"finish_reason\":null}]}\n\n")
		TEXT("data: {\"choices\":[{\"delta\":{},\"finish_reason\":\"stop\"}],\"timings\":{\"prompt_n\":3,\"cache_n\":2885,\"predicted_n\":2,\"predicted_per_second\":50.5,\"prompt_ms\":12.5}}\n\n")
		TEXT("data: [DONE]\n\n")
		TEXT("data: {\"choices\":[{\"delta\":{\"content\":\"after done\"}}]}\n\n");

	const FSpellLlmResult Result = FSpellLlmClient::ParseStream(Stream);
	TestEqual(TEXT("text"), Result.Text, FString(TEXT("{\"name\"")));
	TestEqual(TEXT("finish reason"), Result.FinishReason, FString(TEXT("stop")));
	TestEqual(TEXT("prompt tokens"), Result.PromptTokens, 3);
	TestEqual(TEXT("cached tokens"), Result.CachedTokens, 2885);
	TestEqual(TEXT("output tokens"), Result.OutputTokens, 2);
	TestEqual(TEXT("reasoning"), Result.ReasoningChars, 3);
	return true;
}

#endif
