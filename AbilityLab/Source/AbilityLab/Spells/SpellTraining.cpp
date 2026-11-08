#include "SpellTraining.h"

#include "AbilityLab.h"
#include "Components/StaticMeshComponent.h"
#include "DrawDebugHelpers.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Dom/JsonObject.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"
#include "GameFramework/PlayerStart.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "SpellAttacker.h"
#include "SpellBody.h"
#include "SpellComponents.h"
#include "SpellForgeSubsystem.h"
#include "SpellFx.h"
#include "SpellInterpreter.h"
#include "SpellProjectile.h"
#include "UObject/ConstructorHelpers.h"

namespace
{
	// DECISION: first guesses for the training ground; all in cm, cm/s or seconds
	constexpr double ArenaHeight = 4000.0;
	constexpr double ArenaSize = 4000.0;
	constexpr double ShootInterval = 2.0;
	constexpr double ShootRange = 3500.0;
	constexpr double TrainingShotSpeed = 1200.0;
	constexpr float TrainingShotDamage = 5.f;

	const TCHAR* CubePath = TEXT("/Game/LevelPrototyping/Meshes/SM_Cube.SM_Cube");
	const TCHAR* CylinderPath = TEXT("/Game/LevelPrototyping/Meshes/SM_Cylinder.SM_Cylinder");
	const TCHAR* FlatMaterialPath = TEXT("/Game/LevelPrototyping/Materials/M_FlatCol.M_FlatCol");

	/** Where each target stands: X to the right, Y away from where the player arrives, in metres from the middle. */
	struct FPlacement
	{
		ESpellTargetKind Kind;
		double X;
		double Y;
	};

	const FPlacement Layout[] = {
		// the shooters stand furthest back, with nothing between them and where the player arrives
		{ ESpellTargetKind::Shooter, -6.0, 17.0 },
		{ ESpellTargetKind::Shooter, 6.0, 17.0 },
		{ ESpellTargetKind::Dummy, -3.0, 8.0 },
		{ ESpellTargetKind::Dummy, 3.0, 8.0 },
		{ ESpellTargetKind::Ally, -9.0, 2.0 },
		{ ESpellTargetKind::MovableBox, 8.0, 3.0 },
		{ ESpellTargetKind::MovableBox, 10.0, 3.0 },
		{ ESpellTargetKind::MovableBox, 12.0, 3.0 },
		{ ESpellTargetKind::DestructibleCrate, -12.0, 8.0 },
		{ ESpellTargetKind::DestructibleCrate, -12.0, 10.0 },
		{ ESpellTargetKind::FlammableCrate, -14.0, 12.0 },
		{ ESpellTargetKind::ConductivePillar, 14.0, 12.0 },
	};

	bool HasParam(const TCHAR* Name)
	{
		return FParse::Param(FCommandLine::Get(), Name);
	}

	template <typename T>
	int32 DestroyAll(UWorld* World)
	{
		int32 Count = 0;
		for (TActorIterator<T> It(World); It; ++It)
		{
			It->Destroy();
			++Count;
		}
		return Count;
	}

	template <typename T>
	int32 CountAll(UWorld* World)
	{
		int32 Count = 0;
		for (TActorIterator<T> It(World); It; ++It)
		{
			Count += It->IsActorBeingDestroyed() ? 0 : 1;
		}
		return Count;
	}
}

// --- targets --------------------------------------------------------------------------

ASpellTrainingTarget::ASpellTrainingTarget()
{
	PrimaryActorTick.bCanEverTick = true;

	Mesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Mesh"));
	RootComponent = Mesh;

	static ConstructorHelpers::FObjectFinder<UStaticMesh> Cube(CubePath);
	static ConstructorHelpers::FObjectFinder<UStaticMesh> Cylinder(CylinderPath);
	static ConstructorHelpers::FObjectFinder<UMaterialInterface> Flat(FlatMaterialPath);
	CubeMesh = Cube.Object;
	CylinderMesh = Cylinder.Object;
	FlatMaterial = Flat.Object;
}

void ASpellTrainingTarget::Setup(ESpellTargetKind InKind)
{
	Kind = InKind;
	bool bPhysics = true;
	bool bUpright = false;
	FVector Scale(0.8);
	UStaticMesh* Shape = CubeMesh;

	switch (Kind)
	{
	case ESpellTargetKind::Dummy:
		Label = TEXT("Dummy"); Color = FColor(255, 140, 30); MaxHealth = 100.f;
		Tags = { TEXT("Creature"), TEXT("Enemy") };
		Shape = CylinderMesh; Scale = FVector(0.6, 0.6, 1.8); bUpright = true;
		break;
	case ESpellTargetKind::Shooter:
		Label = TEXT("Shooter"); Color = FColor(220, 30, 30); MaxHealth = 60.f;
		Tags = { TEXT("Creature"), TEXT("Enemy") };
		Shape = CylinderMesh; Scale = FVector(0.7, 0.7, 1.6); bUpright = true;
		break;
	case ESpellTargetKind::Ally:
		Label = TEXT("Ally"); Color = FColor(40, 200, 70); MaxHealth = 100.f;
		Tags = { TEXT("Creature"), TEXT("Ally") };
		Shape = CylinderMesh; Scale = FVector(0.6, 0.6, 1.8); bUpright = true;
		break;
	case ESpellTargetKind::MovableBox:
		Label = TEXT("Box"); Color = FColor(50, 110, 230);
		Tags = { TEXT("Movable") };
		break;
	case ESpellTargetKind::DestructibleCrate:
		Label = TEXT("Crate"); Color = FColor(140, 90, 45); MaxHealth = 40.f;
		Tags = { TEXT("Destructible"), TEXT("Movable") };
		break;
	case ESpellTargetKind::FlammableCrate:
		Label = TEXT("Flammable"); Color = FColor(200, 80, 20); MaxHealth = 30.f;
		Tags = { TEXT("Flammable"), TEXT("Movable") };
		break;
	case ESpellTargetKind::ConductivePillar:
		Label = TEXT("Metal"); Color = FColor(150, 150, 160);
		Tags = { TEXT("Conductive") };
		Shape = CylinderMesh; Scale = FVector(0.5, 0.5, 2.5); bPhysics = false;
		break;
	}
	// the ally starts hurt, so healing has something to show
	Health = Kind == ESpellTargetKind::Ally ? MaxHealth * 0.5f : MaxHealth;

	Mesh->SetMobility(EComponentMobility::Movable);
	Mesh->SetStaticMesh(Shape);
	Mesh->SetWorldScale3D(Scale);
	if (FlatMaterial)
	{
		UMaterialInstanceDynamic* Material = UMaterialInstanceDynamic::Create(FlatMaterial, this);
		Material->SetVectorParameterValue(TEXT("Base Color"), FLinearColor(Color));
		Material->SetVectorParameterValue(TEXT("Color"), FLinearColor(Color));
		Mesh->SetMaterial(0, Material);
	}
	if (bPhysics)
	{
		// PhysicsBody: spells find it, impulses move it, levitating lifts it
		Mesh->SetCollisionProfileName(TEXT("PhysicsActor"));
		if (bUpright)
		{
			// creatures don't topple; a push slides them instead
			Mesh->BodyInstance.bLockXRotation = true;
			Mesh->BodyInstance.bLockYRotation = true;
			Mesh->BodyInstance.SetDOFLock(EDOFMode::SixDOF);
		}
		Mesh->SetSimulatePhysics(true);
	}
	else
	{
		Mesh->SetCollisionProfileName(TEXT("BlockAllDynamic"));
	}
}

void ASpellTrainingTarget::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	const FVector Top = GetActorLocation() + FVector::UpVector * (GetComponentsBoundingBox().GetExtent().Z + 30.0);
	const FString Text = MaxHealth > 0.f ? FString::Printf(TEXT("%s %.0f/%.0f"), *Label, Health, MaxHealth) : Label;
	DrawDebugString(GetWorld(), Top, Text, nullptr, Color, 0.f, true);

	if (Kind == ESpellTargetKind::Shooter)
	{
		ShotTimer += DeltaSeconds;
		if (ShotTimer >= ShootInterval)
		{
			ShotTimer = 0.0;
			Shoot();
		}
	}
}

void ASpellTrainingTarget::Shoot()
{
	const APlayerController* Controller = GetWorld()->GetFirstPlayerController();
	const APawn* Player = Controller ? Controller->GetPawn() : nullptr;
	// an invisible player isn't shot at: `invisible` (v0.3) does something here
	if (!Player || Player->IsHidden() || FVector::Dist(Player->GetActorLocation(), GetActorLocation()) > ShootRange)
	{
		return;
	}
	const FVector Muzzle = GetActorLocation() + FVector::UpVector * GetComponentsBoundingBox().GetExtent().Z * 0.6;
	const FVector Direction = (Player->GetActorLocation() - Muzzle).GetSafeNormal();
	FActorSpawnParameters Params;
	Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	if (ASpellAttackShot* Shot = GetWorld()->SpawnActor<ASpellAttackShot>(Muzzle + Direction * 80.0, Direction.Rotation(), Params))
	{
		Shot->Launch(this, Direction * TrainingShotSpeed, TrainingShotDamage);
	}
}

void ASpellTrainingTarget::ApplyDamage(float Damage, AActor* DamageCauser, const FVector& DamageLocation, const FVector& DamageImpulse)
{
	if (MaxHealth <= 0.f || Health <= 0.f)
	{
		return;
	}
	Health = FMath::Max(0.f, Health - Damage);
	if (Health <= 0.f)
	{
		HandleDeath();
	}
}

void ASpellTrainingTarget::HandleDeath()
{
	// `kill` comes here directly; damage when the health runs out
	SpellInterpreter::Report(FString::Printf(TEXT("%s is gone"), *Label), Color);
	SpellFx::Vanish(GetWorld(), GetActorLocation(), Color);
	Destroy();
}

void ASpellTrainingTarget::ApplyHealing(float Healing, AActor* Healer)
{
	if (MaxHealth > 0.f)
	{
		Health = FMath::Min(MaxHealth, Health + Healing);
	}
}

void ASpellTrainingTarget::NotifyDanger(const FVector& DangerLocation, AActor* DangerSource)
{
}

// --- the training ground --------------------------------------------------------------

bool USpellTrainingSubsystem::DoesSupportWorldType(const EWorldType::Type WorldType) const
{
	return WorldType == EWorldType::Game || WorldType == EWorldType::PIE;
}

TStatId USpellTrainingSubsystem::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(USpellTrainingSubsystem, STATGROUP_Tickables);
}

void USpellTrainingSubsystem::OnWorldBeginPlay(UWorld& InWorld)
{
	Super::OnWorldBeginPlay(InWorld);

	bTest = HasParam(TEXT("SpellTrainingTest"));
	const bool bOtherTest = HasParam(TEXT("SpellSmokeTest")) || HasParam(TEXT("SpellSmokeCorpus"))
		|| HasParam(TEXT("SpellForgeTest")) || HasParam(TEXT("SpellUiTest"));
	if (bOtherTest && !bTest)
	{
		return;
	}

	BuildPlatform(InWorld);
	SpawnTargets();
	bBuilt = true;
	SpellInterpreter::Report(TEXT("Training ground: T takes you there and back, R resets it"), FColor::Cyan);
}

void USpellTrainingSubsystem::BuildPlatform(UWorld& World)
{
	for (TActorIterator<APlayerStart> Start(&World); Start; ++Start)
	{
		Origin = Start->GetActorLocation();
		Forward = Start->GetActorForwardVector().GetSafeNormal2D(UE_SMALL_NUMBER, FVector::ForwardVector);
		break;
	}
	Right = FVector::CrossProduct(FVector::UpVector, Forward);
	Origin += FVector::UpVector * ArenaHeight;

	FActorSpawnParameters Params;
	Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	AStaticMeshActor* Platform = World.SpawnActor<AStaticMeshActor>(Origin, Forward.Rotation(), Params);
	if (!Platform)
	{
		return;
	}
	UStaticMeshComponent* Floor = Platform->GetStaticMeshComponent();
	Floor->SetMobility(EComponentMobility::Movable);
	Floor->SetStaticMesh(LoadObject<UStaticMesh>(nullptr, CubePath));
	Floor->SetCollisionProfileName(TEXT("BlockAll"));

	// scale to the arena's size from the mesh's own bounds, whatever its pivot
	const FBox Bounds = Floor->GetStaticMesh() ? Floor->GetStaticMesh()->GetBoundingBox() : FBox(FVector(-50.0), FVector(50.0));
	const FVector Size = Bounds.GetSize();
	Floor->SetWorldScale3D(FVector(ArenaSize / FMath::Max(Size.X, 1.0), ArenaSize / FMath::Max(Size.Y, 1.0), 50.0 / FMath::Max(Size.Z, 1.0)));
	// the template's cube may not have its pivot in the middle: centre it under Origin by its bounds,
	// with the top surface at Origin's height
	const FBox Placed = Platform->GetComponentsBoundingBox();
	Platform->AddActorWorldOffset(FVector(Origin.X - Placed.GetCenter().X, Origin.Y - Placed.GetCenter().Y, Origin.Z - Placed.Max.Z));
	SurfaceZ = Origin.Z;
}

void USpellTrainingSubsystem::SpawnTargets()
{
	UWorld* World = GetWorld();
	Targets.Reset();
	FActorSpawnParameters Params;
	Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	for (const FPlacement& Place : Layout)
	{
		const FVector Location = FVector(Origin.X, Origin.Y, SurfaceZ) + Right * Place.X * 100.0 + Forward * Place.Y * 100.0;
		// facing the player's arrival point
		ASpellTrainingTarget* Target = World->SpawnActor<ASpellTrainingTarget>(Location, (-Forward).Rotation(), Params);
		if (!Target)
		{
			continue;
		}
		Target->Setup(Place.Kind);
		// stand on the floor, whatever the mesh's pivot
		const FBox Box = Target->GetComponentsBoundingBox();
		Target->AddActorWorldOffset(FVector(0.0, 0.0, SurfaceZ - Box.Min.Z + 2.0), false, nullptr, ETeleportType::TeleportPhysics);
		Targets.Add(Target);
	}
	LayoutCount = UE_ARRAY_COUNT(Layout);
}

void USpellTrainingSubsystem::Reset()
{
	UWorld* World = GetWorld();
	for (const TWeakObjectPtr<ASpellTrainingTarget>& Target : Targets)
	{
		if (Target.IsValid())
		{
			Target->Destroy();
		}
	}
	// what spells and attacks left behind, anywhere
	const int32 Leftovers = DestroyAll<ASpellBody>(World) + DestroyAll<ASpellProjectile>(World) + DestroyAll<ASpellAttackShot>(World);
	if (const APlayerController* Controller = World->GetFirstPlayerController())
	{
		if (APawn* Player = Controller->GetPawn())
		{
			USpellStateComponent::ClearStates(Player);
			if (USpellHealthComponent* Health = USpellHealthComponent::Of(Player))
			{
				Health->Refill();
			}
		}
	}
	SpawnTargets();
	SpellInterpreter::Report(FString::Printf(TEXT("training ground reset (%d spell leftovers cleared)"), Leftovers), FColor::Cyan);
}

void USpellTrainingSubsystem::TogglePlayer(APawn* Player)
{
	if (!bPlayerInArena)
	{
		ReturnLocation = Player->GetActorLocation();
		const FVector Arrival = FVector(Origin.X, Origin.Y, SurfaceZ + 120.0) - Forward * 1200.0;
		Player->TeleportTo(Arrival, Forward.Rotation());
		if (APlayerController* Controller = Cast<APlayerController>(Player->GetController()))
		{
			Controller->SetControlRotation(Forward.Rotation());
		}
		bPlayerInArena = true;
		SpellInterpreter::Report(TEXT("training ground: R resets it, T takes you back"), FColor::Cyan);
	}
	else
	{
		Player->TeleportTo(ReturnLocation, Player->GetActorRotation());
		bPlayerInArena = false;
	}
}

int32 USpellTrainingSubsystem::CountLiving(ESpellTargetKind Kind) const
{
	int32 Count = 0;
	for (const TWeakObjectPtr<ASpellTrainingTarget>& Target : Targets)
	{
		Count += Target.IsValid() && !Target->IsActorBeingDestroyed() && Target->GetKind() == Kind ? 1 : 0;
	}
	return Count;
}

void USpellTrainingSubsystem::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	if (!bBuilt)
	{
		return;
	}
	APlayerController* Controller = GetWorld()->GetFirstPlayerController();
	APawn* Player = Controller ? Controller->GetPawn() : nullptr;
	if (!Player)
	{
		return;
	}
	if (bTest)
	{
		TickTest(DeltaTime, Player);
		return;
	}

	// not while the player types a spell at the altar
	const USpellForgeSubsystem* Forge = GetWorld()->GetSubsystem<USpellForgeSubsystem>();
	if (Forge && Forge->IsTyping())
	{
		return;
	}
	if (Controller->WasInputKeyJustPressed(EKeys::T))
	{
		TogglePlayer(Player);
	}
	if (Controller->WasInputKeyJustPressed(EKeys::R))
	{
		Reset();
	}
}

void USpellTrainingSubsystem::TickTest(float DeltaTime, APawn* Player)
{
	// -SpellTrainingTest: go up, see shots fly, kill a shooter, reset, check everything is back
	TestTime += DeltaTime;
	const auto Check = [this](const TCHAR* What, bool bPassed)
	{
		UE_LOG(LogAbilityLab, Display, TEXT("[TrainingTest] %s: %s"), bPassed ? TEXT("PASS") : TEXT("FAIL"), What);
		TestFailures += bPassed ? 0 : 1;
	};

	if (TestStep == 0 && TestTime > 2.0)
	{
		Check(TEXT("all targets are there"), CountLiving(ESpellTargetKind::Shooter) == 2 && Targets.Num() == LayoutCount);
		TogglePlayer(Player);
		++TestStep;
	}
	else if (TestStep == 1 && TestTime > 7.0)
	{
		Check(TEXT("the shooters shoot at the player"), CountAll<ASpellAttackShot>(GetWorld()) > 0);
		bool bAllUp = true;
		for (const TWeakObjectPtr<ASpellTrainingTarget>& Target : Targets)
		{
			bAllUp &= Target.IsValid() && Target->GetActorLocation().Z > SurfaceZ;
		}
		Check(TEXT("every target stands on the platform"), bAllUp);
		const double Below = SurfaceZ;
		Check(TEXT("the player stands on the platform"), Player->GetActorLocation().Z > Below);
		const USpellHealthComponent* Health = USpellHealthComponent::Of(Player);
		Check(TEXT("a shot costs the player health"), Health && Health->GetHealth() < Health->GetMaxHealth());

		// a wall between the player and the shooters; shots already past it may still land
		const FString Wall = TEXT("{\"name\":\"Test Wall\",\"style\":{\"element\":\"earth\"},\"body\":{\"type\":\"barrier\",")
			TEXT("\"at\":{\"anchor\":\"caster\",\"offset\":{\"forward\":3}},\"shape\":{\"kind\":\"box\",\"width\":8,\"height\":5,\"depth\":1},")
			TEXT("\"lifetime\":10,\"blocks\":[\"projectiles\"]}}");
		TSharedPtr<FJsonObject> Program;
		FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Wall), Program);
		SpellInterpreter::CastNamed(Program, TEXT("Test Wall"), Player);
		TestBlocked = ASpellAttackShot::BlockedCount;
		++TestStep;
	}
	else if (TestStep == 2 && TestTime > 8.5)
	{
		const USpellHealthComponent* Health = USpellHealthComponent::Of(Player);
		TestHealth = Health ? Health->GetHealth() : 0.f;
		++TestStep;
	}
	else if (TestStep == 3 && TestTime > 14.0)
	{
		const USpellHealthComponent* Health = USpellHealthComponent::Of(Player);
		Check(TEXT("a barrier stops the shots"), ASpellAttackShot::BlockedCount > TestBlocked);
		Check(TEXT("behind the barrier the player isn't hit"), Health && Health->GetHealth() >= TestHealth);
		for (const TWeakObjectPtr<ASpellTrainingTarget>& Target : Targets)
		{
			if (Target.IsValid() && Target->GetKind() == ESpellTargetKind::Shooter)
			{
				Target->ApplyDamage(1000.f, Player, Target->GetActorLocation(), FVector::ZeroVector);
				break;
			}
		}
		USpellStateComponent::ApplyState(Player, TEXT("slowed"), 30.0);
		++TestStep;
	}
	else if (TestStep == 4 && TestTime > 15.0)
	{
		Check(TEXT("a shooter dies when its health runs out"), CountLiving(ESpellTargetKind::Shooter) == 1);
		Reset();
		++TestStep;
	}
	else if (TestStep == 5 && TestTime > 16.0)
	{
		const USpellHealthComponent* Health = USpellHealthComponent::Of(Player);
		Check(TEXT("reset brings every target back"), CountLiving(ESpellTargetKind::Shooter) == 2 && Targets.Num() == LayoutCount);
		Check(TEXT("reset clears the player's states"), !USpellStateComponent::HasState(Player, TEXT("slowed")));
		Check(TEXT("reset refills the player's health"), Health && Health->GetHealth() >= Health->GetMaxHealth());
		TogglePlayer(Player);
		Check(TEXT("T takes the player back down"), Player->GetActorLocation().Z < SurfaceZ);
		UE_LOG(LogAbilityLab, Display, TEXT("[TrainingTest] done, %d failures"), TestFailures);
		FPlatformMisc::RequestExit(false);
		++TestStep;
	}
}
