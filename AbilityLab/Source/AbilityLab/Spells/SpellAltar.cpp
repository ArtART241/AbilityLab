#include "SpellAltar.h"

#include "Components/PointLightComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Materials/MaterialInterface.h"
#include "UObject/ConstructorHelpers.h"

namespace
{
	const FLinearColor AltarStone(0.08f, 0.07f, 0.12f);
	const FLinearColor AltarCrystal(0.45f, 0.15f, 1.f);

	void Paint(UStaticMeshComponent* Mesh, const FLinearColor& Color)
	{
		if (UMaterialInstanceDynamic* Material = Mesh->CreateDynamicMaterialInstance(0))
		{
			Material->SetVectorParameterValue(TEXT("Color"), Color);
		}
	}
}

ASpellAltar::ASpellAltar()
{
	static ConstructorHelpers::FObjectFinder<UStaticMesh> Cylinder(TEXT("/Engine/BasicShapes/Cylinder.Cylinder"));
	static ConstructorHelpers::FObjectFinder<UStaticMesh> Sphere(TEXT("/Engine/BasicShapes/Sphere.Sphere"));
	static ConstructorHelpers::FObjectFinder<UMaterialInterface> Material(TEXT("/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial"));

	Pedestal = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Pedestal"));
	RootComponent = Pedestal;
	Pedestal->SetStaticMesh(Cylinder.Object);
	Pedestal->SetMaterial(0, Material.Object);
	Pedestal->SetRelativeScale3D(FVector(0.8, 0.8, 1.0)); // the basic shapes are 1 m in every direction
	Pedestal->SetCollisionProfileName(TEXT("BlockAll"));
	Pedestal->SetMobility(EComponentMobility::Movable); // spawned at runtime, so nothing is baked

	Crystal =CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Crystal"));
	Crystal->SetupAttachment(Pedestal);
	Crystal->SetStaticMesh(Sphere.Object);
	Crystal->SetMaterial(0, Material.Object);
	Crystal->SetRelativeLocation(FVector(0.0, 0.0, 85.0));
	Crystal->SetRelativeScale3D(FVector(0.6, 0.6, 0.6));
	Crystal->SetCollisionProfileName(TEXT("BlockAll"));
	Crystal->SetMobility(EComponentMobility::Movable);

	Glow = CreateDefaultSubobject<UPointLightComponent>(TEXT("Glow"));
	Glow->SetupAttachment(Crystal);
	Glow->SetMobility(EComponentMobility::Movable);
	Glow->SetLightColor(AltarCrystal);
	Glow->SetIntensity(4000.f);
	Glow->SetAttenuationRadius(600.f);
}

void ASpellAltar::BeginPlay()
{
	Super::BeginPlay();
	Paint(Pedestal, AltarStone);
	Paint(Crystal, AltarCrystal);
}
