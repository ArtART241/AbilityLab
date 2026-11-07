#include "SpellInventory.h"

int32 FSpellInventory::Add(const FString& Name, const FString& Description, const TSharedPtr<FJsonObject>& Program, FString* OutReplaced)
{
	int32 Target = INDEX_NONE;
	for (int32 Slot = 0; Slot < NumSlots && Target == INDEX_NONE; ++Slot)
	{
		if (!Slots[Slot].IsSet())
		{
			Target = Slot;
		}
	}
	if (Target == INDEX_NONE)
	{
		Target = 0;
		for (int32 Slot = 1; Slot < NumSlots; ++Slot)
		{
			if (Slots[Slot]->Age < Slots[Target]->Age)
			{
				Target = Slot;
			}
		}
		if (OutReplaced)
		{
			*OutReplaced = Slots[Target]->Name;
		}
	}

	FEntry Entry;
	Entry.Name = Name;
	Entry.Description = Description;
	Entry.Program = Program;
	Entry.Age = NextAge++;
	Slots[Target] = MoveTemp(Entry);
	return Target;
}

const FSpellInventory::FEntry* FSpellInventory::Get(int32 Slot) const
{
	return Slot >= 0 && Slot < NumSlots && Slots[Slot].IsSet() ? &Slots[Slot].GetValue() : nullptr;
}
