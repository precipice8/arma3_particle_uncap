/*
	b0s particle uncap - postInit

	1) Re-applies the ceiling removal (idempotent).
	2) Registers the "Particle cap" slider in CBA Addon Options (if CBA is loaded).
	3) Applies the current slider value via the extension's "cap <value>" command.

	Effective cap = min(config particlesHardLimit, slider value).
*/

// 1) ceilings off (idempotent)
private _uncap = "particle_uncap" callExtension "";
diag_log format ["[b0s_particle_uncap] postInit uncap: %1", _uncap];

// 2) CBA slider (once per session)
if (isClass (configFile >> "CfgPatches" >> "cba_main") && {!isNil "CBA_fnc_addSetting"} && {isNil "b0s_puncap_registered"}) then
{
	b0s_puncap_registered = true;
	[
		"b0s_puncap_cap", // setting name (contains tag)
		"SLIDER",
		["Particle cap", "Maximum concurrent engine particles. Effective cap = min(config value, this). Requires particle_uncap.dll in the Arma 3 root folder."],
		"b0s particle uncap", // category shown in Addon Options
		[5000, 200000, 64000, 0, false], // min, max, default, trailing decimals, isPercentage
		0, // isGlobal: 0 = client-local
		{
			private _value = if (_this isEqualType []) then { _this select 0 } else { _this };
			_value = round _value;
			private _result = "particle_uncap" callExtension ("cap " + str _value);
			diag_log format ["[b0s_particle_uncap] slider cap %1 -> %2", _value, _result];
		}
	] call CBA_fnc_addSetting;
	diag_log "[b0s_particle_uncap] CBA slider registered";
};

// 3) apply the current slider value (CBA also runs the on-change script once at
//    mission start; this covers the case where it does not)
private _cap = 64000;
if (!isNil "CBA_settings_fnc_get") then
{
	private _v = "b0s_puncap_cap" call CBA_settings_fnc_get;
	if (!isNil "_v") then { _cap = _v; };
};
_cap = round _cap;
private _applied = "particle_uncap" callExtension ("cap " + str _cap);
diag_log format ["[b0s_particle_uncap] applied cap %1: %2", _cap, _applied];
