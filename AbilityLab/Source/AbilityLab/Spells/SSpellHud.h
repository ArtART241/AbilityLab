#pragma once

#include "Brushes/SlateColorBrush.h"
#include "CoreMinimal.h"
#include "SpellInventory.h"
#include "Widgets/DeclarativeSyntaxSupport.h"
#include "Widgets/SCompoundWidget.h"

class SEditableTextBox;

DECLARE_DELEGATE_OneParam(FOnSpellPromptSubmitted, const FString&);

/** What the HUD shows; the forge writes it every frame. */
struct FSpellHudView
{
	FText Hint;
	FText Status;
	FLinearColor StatusColor = FLinearColor::White;

	bool bBuilding = false;
	float Progress = 0.f;
	FText ProgressLabel;

	FText SlotNames[FSpellInventory::NumSlots];
	bool bSlotFilled[FSpellInventory::NumSlots] = {};
	int32 NewestSlot = INDEX_NONE;

	/** Below 0: no health bar */
	float Health = -1.f;
	float MaxHealth = 100.f;
	/** 1 right after a hit, then fading */
	float HitFlash = 0.f;
};

/**
 *  The game's HUD: the five spell slots, the loading bar, status lines and the text box.
 *
 *  DECISION: plain Slate in C++ instead of a UMG Widget Blueprint. The whole HUD is then reviewable
 *  text in git, with no binary asset and nothing to wire up in the editor, and it needs no styling
 *  for now. A designed HUD would move to UMG.
 */
class SSpellHud : public SCompoundWidget
{
public:
	SLATE_BEGIN_ARGS(SSpellHud) {}
		SLATE_EVENT(FOnSpellPromptSubmitted, OnSubmitted)
		SLATE_EVENT(FSimpleDelegate, OnCancelled)
	SLATE_END_ARGS()

	void Construct(const FArguments& InArgs);

	void SetView(const FSpellHudView& InView) { View = InView; }

	void OpenPrompt();
	void ClosePrompt();
	bool IsPromptOpen() const { return bPromptOpen; }

	/** For the player controller's input mode. */
	TSharedPtr<SWidget> PromptFocusTarget() const;

	virtual FReply OnPreviewKeyDown(const FGeometry& MyGeometry, const FKeyEvent& InKeyEvent) override;
	virtual void Tick(const FGeometry& AllottedGeometry, const double InCurrentTime, const float InDeltaTime) override;

private:
	void HandleCommitted(const FText& Text, ETextCommit::Type CommitType);

	TSharedRef<SWidget> BuildSlots();
	TSharedRef<SWidget> BuildPrompt();

	FSpellHudView View;
	FOnSpellPromptSubmitted OnSubmitted;
	FSimpleDelegate OnCancelled;

	TSharedPtr<SEditableTextBox> TextBox;
	bool bPromptOpen = false;

	FSlateColorBrush WhiteBrush = FSlateColorBrush(FLinearColor::White);
};
