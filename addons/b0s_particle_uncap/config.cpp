class CfgPatches
{
	class b0s_particle_uncap
	{
		name = "b0s particle uncap";
		author = "b0s";
		requiredAddons[] = {"A3_Data_F", "A3_Ui_F"};
		units[] = {};
		weapons[] = {};
	};
};

class CfgFunctions
{
	class b0s_particle_uncap
	{
		tag = "b0s_puncap";
		class functions
		{
			file = "x\b0s\addons\particle_uncap";
			class preInit { preInit = 1; };
			class postInit { postInit = 1; };
		};
	};
};

// Raised particle preset values. The particle_uncap extension removes the
// hardcoded engine ceilings (18000/16000/19000 globals); the effective cap is
// then min(this config, the CBA slider value). requiredAddons includes A3_Ui_F
// so this addon loads AFTER ui_f (vanilla definer of Particles >> VeryHigh)
// and this override wins the config merge against vanilla's 18000.
class CfgVideoOptions
{
	class Particles
	{
		class VeryHigh
		{
			text = "$STR_A3_OPTIONS_VERYHIGH";
			particlesSoftLimit = 1000000;
			particlesHardLimit = 1000000;
			smokeGenMinDist = 400;
			smokeGenMaxDist = 1600;
			smokeSizeCoef = 2.6;
			smokeIntervalCoef = 4;
			smokeZoomCoef = 1.42857;
			highQualityShader = 1;
			numFullSizeParticles = 1000;
			qualityLevel = 2;
		};
	};
};
