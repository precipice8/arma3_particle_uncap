/*
	b0s particle uncap - preInit

	Applies the particle cap removal as early as possible via the
	particle_uncap extension (particle_uncap.dll must sit in the Arma 3
	root folder). Idempotent; postInit applies the slider value on top.
*/

private _result = "particle_uncap" callExtension "";
b0s_puncap_lastResult = _result;
diag_log format ["[b0s_particle_uncap] preInit uncap: %1", _result];
