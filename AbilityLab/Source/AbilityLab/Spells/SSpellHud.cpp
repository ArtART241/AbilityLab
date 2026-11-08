#include "SSpellHud.h"

#include "Framework/Application/SlateApplication.h"
#include "Input/Events.h"
#include "InputCoreTypes.h"
#include "Styling/CoreStyle.h"
#include "Widgets/Input/SEditableTextBox.h"
#include "Widgets/Layout/SBorder.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/Notifications/SProgressBar.h"
#include "Widgets/SBoxPanel.h"
#include "Widgets/SOverlay.h"
#include "Widgets/Text/STextBlock.h"

#define LOCTEXT_NAMESPACE "SpellHud"

namespace
{
	const FLinearColor PanelColor(0.f, 0.f, 0.f, 0.7f);
	const FLinearColor EmptySlotColor(0.f, 0.f, 0.f, 0.35f);
	const FLinearColor FilledSlotColor(0.12f, 0.06f, 0.28f, 0.85f);
	const FLinearColor NewestSlotColor(0.3f, 0.12f, 0.65f, 0.95f);
	const FLinearColor BarColor(0.55f, 0.25f, 1.f);
	const FLinearColor HealthColor(0.85f, 0.12f, 0.12f);

	FSlateFontInfo Font(int32 Size, const FName Style = TEXT("Regular"))
	{
		return FCoreStyle::GetDefaultFontStyle(Style, Size);
	}
}

void SSpellHud::Construct(const FArguments& InArgs)
{
	OnSubmitted = InArgs._OnSubmitted;
	OnCancelled = InArgs._OnCancelled;

	// nothing here may catch the mouse while the game runs; only the open text box does
	SetVisibility(EVisibility::SelfHitTestInvisible);

	ChildSlot
	[
		SNew(SOverlay)

		// a red tint over the whole screen when the player is hit
		+ SOverlay::Slot()
		[
			SNew(SBorder)
			.Visibility_Lambda([this] { return View.HitFlash > 0.f ? EVisibility::HitTestInvisible : EVisibility::Collapsed; })
			.BorderImage(&WhiteBrush)
			.BorderBackgroundColor_Lambda([this] { return FSlateColor(FLinearColor(0.8f, 0.f, 0.f, 0.3f * View.HitFlash)); })
		]

		+ SOverlay::Slot()
		.HAlign(HAlign_Left)
		.VAlign(VAlign_Bottom)
		.Padding(24.f, 0.f, 0.f, 24.f)
		[
			SNew(SBox)
			.WidthOverride(280.f)
			.Visibility_Lambda([this] { return View.Health >= 0.f ? EVisibility::HitTestInvisible : EVisibility::Collapsed; })
			[
				SNew(SBorder)
				.BorderImage(&WhiteBrush)
				.BorderBackgroundColor(PanelColor)
				.Padding(10.f, 6.f)
				[
					SNew(SVerticalBox)

					+ SVerticalBox::Slot()
					.AutoHeight()
					.Padding(0.f, 0.f, 0.f, 4.f)
					[
						SNew(STextBlock)
						.Text_Lambda([this] { return FText::FromString(FString::Printf(TEXT("Health %.0f / %.0f"), View.Health, View.MaxHealth)); })
						.Font(Font(12))
					]

					+ SVerticalBox::Slot()
					.AutoHeight()
					[
						SNew(SBox)
						.HeightOverride(14.f)
						[
							SNew(SProgressBar)
							.Percent_Lambda([this] { return TOptional<float>(View.MaxHealth > 0.f ? View.Health / View.MaxHealth : 0.f); })
							.FillColorAndOpacity(HealthColor)
						]
					]
				]
			]
		]

		+ SOverlay::Slot()
		.HAlign(HAlign_Center)
		.VAlign(VAlign_Center)
		.Padding(0.f, 180.f, 0.f, 0.f)
		[
			SNew(SBorder)
			.Visibility_Lambda([this] { return View.Hint.IsEmpty() ? EVisibility::Collapsed : EVisibility::HitTestInvisible; })
			.BorderImage(&WhiteBrush)
			.BorderBackgroundColor(PanelColor)
			.Padding(12.f, 6.f)
			[
				SNew(STextBlock)
				.Text_Lambda([this] { return View.Hint; })
				.Font(Font(16, TEXT("Bold")))
			]
		]

		+ SOverlay::Slot()
		.HAlign(HAlign_Center)
		.VAlign(VAlign_Bottom)
		.Padding(0.f, 0.f, 0.f, 20.f)
		[
			SNew(SVerticalBox)
			.Visibility(EVisibility::HitTestInvisible)

			+ SVerticalBox::Slot()
			.AutoHeight()
			.HAlign(HAlign_Center)
			.Padding(0.f, 0.f, 0.f, 8.f)
			[
				SNew(SBorder)
				.Visibility_Lambda([this] { return View.Status.IsEmpty() ? EVisibility::Collapsed : EVisibility::HitTestInvisible; })
				.BorderImage(&WhiteBrush)
				.BorderBackgroundColor(PanelColor)
				.Padding(12.f, 6.f)
				[
					SNew(STextBlock)
					.Text_Lambda([this] { return View.Status; })
					.ColorAndOpacity_Lambda([this] { return FSlateColor(View.StatusColor); })
					.Font(Font(14))
					.WrapTextAt(900.f)
					.Justification(ETextJustify::Center)
				]
			]

			+ SVerticalBox::Slot()
			.AutoHeight()
			.HAlign(HAlign_Center)
			.Padding(0.f, 0.f, 0.f, 8.f)
			[
				SNew(SBox)
				.WidthOverride(620.f)
				.Visibility_Lambda([this] { return View.bBuilding ? EVisibility::HitTestInvisible : EVisibility::Collapsed; })
				[
					SNew(SBorder)
					.BorderImage(&WhiteBrush)
					.BorderBackgroundColor(PanelColor)
					.Padding(10.f, 6.f)
					[
						SNew(SVerticalBox)

						+ SVerticalBox::Slot()
						.AutoHeight()
						.Padding(0.f, 0.f, 0.f, 4.f)
						[
							SNew(STextBlock)
							.Text_Lambda([this] { return View.ProgressLabel; })
							.Font(Font(12))
						]

						+ SVerticalBox::Slot()
						.AutoHeight()
						[
							SNew(SBox)
							.HeightOverride(14.f)
							[
								SNew(SProgressBar)
								.Percent_Lambda([this] { return TOptional<float>(View.Progress); })
								.FillColorAndOpacity(BarColor)
							]
						]
					]
				]
			]

			+ SVerticalBox::Slot()
			.AutoHeight()
			[
				BuildSlots()
			]
		]

		+ SOverlay::Slot()
		.HAlign(HAlign_Center)
		.VAlign(VAlign_Center)
		[
			BuildPrompt()
		]
	];
}

TSharedRef<SWidget> SSpellHud::BuildSlots()
{
	TSharedRef<SHorizontalBox> Row = SNew(SHorizontalBox);
	for (int32 Slot = 0; Slot < FSpellInventory::NumSlots; ++Slot)
	{
		Row->AddSlot()
		.AutoWidth()
		.Padding(4.f, 0.f)
		[
			SNew(SBox)
			.WidthOverride(170.f)
			.HeightOverride(70.f)
			[
				SNew(SBorder)
				.BorderImage(&WhiteBrush)
				.BorderBackgroundColor_Lambda([this, Slot]
				{
					if (!View.bSlotFilled[Slot])
					{
						return FSlateColor(EmptySlotColor);
					}
					return FSlateColor(Slot == View.NewestSlot ? NewestSlotColor : FilledSlotColor);
				})
				.Padding(8.f, 5.f)
				[
					SNew(SVerticalBox)

					+ SVerticalBox::Slot()
					.AutoHeight()
					[
						SNew(STextBlock)
						.Text(FText::AsNumber(Slot + 1))
						.Font(Font(11, TEXT("Bold")))
						.ColorAndOpacity(FLinearColor(0.75f, 0.75f, 0.75f))
					]

					+ SVerticalBox::Slot()
					.FillHeight(1.f)
					[
						SNew(STextBlock)
						.Text_Lambda([this, Slot] { return View.SlotNames[Slot]; })
						.Font(Font(12))
						.AutoWrapText(true)
					]
				]
			]
		];
	}
	return Row;
}

TSharedRef<SWidget> SSpellHud::BuildPrompt()
{
	return SNew(SBox)
		.WidthOverride(680.f)
		.Visibility_Lambda([this] { return bPromptOpen ? EVisibility::Visible : EVisibility::Collapsed; })
		[
			SNew(SBorder)
			.BorderImage(&WhiteBrush)
			.BorderBackgroundColor(PanelColor)
			.Padding(16.f)
			[
				SNew(SVerticalBox)

				+ SVerticalBox::Slot()
				.AutoHeight()
				.Padding(0.f, 0.f, 0.f, 10.f)
				[
					SNew(STextBlock)
					.Text(LOCTEXT("PromptTitle", "Describe your spell"))
					.Font(Font(16, TEXT("Bold")))
				]

				+ SVerticalBox::Slot()
				.AutoHeight()
				[
					SAssignNew(TextBox, SEditableTextBox)
					.HintText(LOCTEXT("PromptHint", "A fireball that explodes on impact and pushes everything away"))
					.Font(Font(14))
					.ClearKeyboardFocusOnCommit(false)
					.OnTextCommitted(this, &SSpellHud::HandleCommitted)
				]

				+ SVerticalBox::Slot()
				.AutoHeight()
				.Padding(0.f, 10.f, 0.f, 0.f)
				[
					SNew(STextBlock)
					.Text(LOCTEXT("PromptKeys", "Enter: build the spell.  Esc: cancel.  The game keeps running."))
					.Font(Font(11))
					.ColorAndOpacity(FLinearColor(0.75f, 0.75f, 0.75f))
				]
			]
		];
}

void SSpellHud::OpenPrompt()
{
	bPromptOpen = true;
	TextBox->SetText(FText::GetEmpty());
}

void SSpellHud::ClosePrompt()
{
	bPromptOpen = false;
}

TSharedPtr<SWidget> SSpellHud::PromptFocusTarget() const
{
	return TextBox;
}

void SSpellHud::HandleCommitted(const FText& Text, ETextCommit::Type CommitType)
{
	if (bPromptOpen && CommitType == ETextCommit::OnEnter)
	{
		OnSubmitted.ExecuteIfBound(Text.ToString());
	}
}

FReply SSpellHud::OnPreviewKeyDown(const FGeometry& MyGeometry, const FKeyEvent& InKeyEvent)
{
	// in preview, so it comes before the text box and before Esc ends Play in the editor
	if (bPromptOpen && InKeyEvent.GetKey() == EKeys::Escape)
	{
		OnCancelled.ExecuteIfBound();
		return FReply::Handled();
	}
	return FReply::Unhandled();
}

void SSpellHud::Tick(const FGeometry& AllottedGeometry, const double InCurrentTime, const float InDeltaTime)
{
	// a click beside the box must not leave the player typing into nothing
	if (bPromptOpen && TextBox.IsValid() && !TextBox->HasKeyboardFocus())
	{
		FSlateApplication::Get().SetKeyboardFocus(TextBox, EFocusCause::SetDirectly);
	}
}

#undef LOCTEXT_NAMESPACE
