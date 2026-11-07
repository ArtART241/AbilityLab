#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "SpellAltar.generated.h"

class UPointLightComponent;
class UStaticMeshComponent;

/**
 *  The object the player walks up to and clicks on to write a spell. Only a look: what clicking
 *  does is in USpellForgeSubsystem. It has no tags, so spells don't count it as an entity (spec §4.7).
 */
UCLASS()
class ASpellAltar : public AActor
{
	GENERATED_BODY()

public:
	ASpellAltar();

protected:
	virtual void BeginPlay() override;

private:
	UPROPERTY(VisibleAnywhere)
	TObjectPtr<UStaticMeshComponent> Pedestal;

	UPROPERTY(VisibleAnywhere)
	TObjectPtr<UStaticMeshComponent> Crystal;

	UPROPERTY(VisibleAnywhere)
	TObjectPtr<UPointLightComponent> Glow;
};
