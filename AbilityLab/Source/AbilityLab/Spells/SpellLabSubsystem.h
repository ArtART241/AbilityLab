#pragma once

#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "SpellLabSubsystem.generated.h"

/**
 *  Test tool for the spell lab: casts fixtures with the number keys and marks
 *  the aim point. Exists in every running game and touches no template classes.
 */
UCLASS()
class USpellLabSubsystem : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:

	virtual void OnWorldBeginPlay(UWorld& InWorld) override;
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;

protected:

	/** Only running games, not the editor's level or asset previews */
	virtual bool DoesSupportWorldType(const EWorldType::Type WorldType) const override;
};
