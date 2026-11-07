#pragma once

#include "CoreMinimal.h"

class FJsonObject;

/**
 *  The spells the player has built: five slots, keys 1 to 5. When all are full, a new spell
 *  replaces the oldest one.
 *
 *  DECISION: the new spell takes the slot of the one it replaces instead of everything moving
 *  up, so a key keeps meaning the same spell until that spell is replaced.
 *  DECISION: casting doesn't use a spell up. There's no mana or cooldown yet (spec §5.4, open).
 */
class FSpellInventory
{
public:
	static constexpr int32 NumSlots = 5;

	struct FEntry
	{
		FString Name;
		FString Description;
		TSharedPtr<FJsonObject> Program;
		/** Counts up with every added spell; the smallest is the oldest. */
		int64 Age = 0;
	};

	/** Returns the slot the spell went to. OutReplaced: the name of the spell it replaced, if any. */
	int32 Add(const FString& Name, const FString& Description, const TSharedPtr<FJsonObject>& Program, FString* OutReplaced = nullptr);

	/** nullptr if the slot is empty or doesn't exist. */
	const FEntry* Get(int32 Slot) const;

private:
	TOptional<FEntry> Slots[NumSlots];
	int64 NextAge = 0;
};
