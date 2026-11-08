// Copyright Epic Games, Inc. All Rights Reserved.

using UnrealBuildTool;

public class AbilityLab : ModuleRules
{
	public AbilityLab(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;

		PublicDependencyModuleNames.AddRange(new string[] {
			"Core",
			"CoreUObject",
			"Engine",
			"InputCore",
			"EnhancedInput",
			"AIModule",
			"StateTreeModule",
			"GameplayStateTreeModule",
			"UMG",
			"Slate",
			"SlateCore",
			"Json",
			"HTTP",
			"Niagara"
		});

		PrivateDependencyModuleNames.AddRange(new string[] { });

		PublicIncludePaths.AddRange(new string[] {
			"AbilityLab",
			"AbilityLab/Spells",
			"AbilityLab/Variant_Platforming",
			"AbilityLab/Variant_Platforming/Animation",
			"AbilityLab/Variant_Combat",
			"AbilityLab/Variant_Combat/AI",
			"AbilityLab/Variant_Combat/Animation",
			"AbilityLab/Variant_Combat/Gameplay",
			"AbilityLab/Variant_Combat/Interfaces",
			"AbilityLab/Variant_Combat/UI",
			"AbilityLab/Variant_SideScrolling",
			"AbilityLab/Variant_SideScrolling/AI",
			"AbilityLab/Variant_SideScrolling/Gameplay",
			"AbilityLab/Variant_SideScrolling/Interfaces",
			"AbilityLab/Variant_SideScrolling/UI"
		});

		// Uncomment if you are using Slate UI
		// PrivateDependencyModuleNames.AddRange(new string[] { "Slate", "SlateCore" });

		// Uncomment if you are using online features
		// PrivateDependencyModuleNames.Add("OnlineSubsystem");

		// To include OnlineSubsystemSteam, add it to the plugins section in your uproject file with the Enabled attribute set to true
	}
}
