"""tests.py: sanity checks for ECHO. Run: python src/tests.py

Each test either checks a fast block-based routine against the course notes'
literal sample-by-sample recurrence, or checks a physical property such as
Doppler, ITD, or T60. Also tests browser integration and DSP performance.

Prints "ok" per test and "all N tests passed" at the end
"""

import time
import numpy as np
from echo import (
    Curve, DelaySettings, Echo, KeyframePath, PolarPath, ReverbSettings, Room, dsp, sources
)
from echo.spatial import (
    C_SOUND, HEAD, Flyby, Propagation, Static, propagate
)

f_s = 44100
rng = np.random.default_rng(1)

def dominant_freq(x, fs=f_s):
    """Estimate the dominant frequency using a zero-padded FFT"""
    X = np.abs(np.fft.rfft(x*np.hanning(len(x)), 8*len(x)))
    return np.argmax(X)*fs/(8*len(x))


def test_feedback_delay_matches_notes():
    """Verify optimized feedback delay matches the course's circular-buffer recurrence"""
    def notes_version(x, M, g): # pcm-13 circular buffer
        buf, i, y = np.zeros(M), 0, np.zeros(len(x))
        for n in range(len(x)):
            y[n] = x[n] + g*buf[i]
            buf[i] = y[n]
            i = (i + 1) % M
        return y

    x = rng.standard_normal(5000)
    for M, g in [(7, 0.9), (441, 0.7), (1000, 0.95)]:
        assert np.allclose(
            notes_version(x, M, g),
            dsp.feedback_delay(x, M, g)
        )


def test_allpass_is_flat():
    """Verify all-pass filter preserves magnitude across all frequencies"""
    h = dsp.allpass(np.r_[1.0, np.zeros(44099)], 441, 0.7)
    mag = np.abs(np.fft.rfft(h))
    assert 0.99 < mag.min() and mag.max() < 1.01


def test_one_pole_matches_loop():
    """Verify block-based one-pole filtering matches the sample-by-sample recurrence"""
    x = rng.standard_normal(3000)
    a = 0.1 + 0.5*np.repeat(rng.random(3000 // 64+1), 64)[:3000]

    ref, z = np.zeros(3000), 0.0
    for c in range(0, 3000, 64):
        ac = np.clip(a[min(c+32, 2999)], 1e-4, 0.9)
        for n in range(c, min(c+64, 3000)):
            z = (1-ac)*z + ac*x[n]
            ref[n] = z

    assert np.allclose(ref, dsp.one_pole(x, a), atol=1e-9)


def test_fractional_delay_integer_and_half():
    """Verify fractional delay handles integer and half-sample delays correctly"""
    x = rng.standard_normal(100)

    assert np.allclose(
        dsp.fractional_delay(x, np.full(100, 3.0))[3:],
        x[:-3]
    )
    h = dsp.fractional_delay(x, np.full(100, 2.5))[3:]
    assert np.allclose(h, 0.5*(x[1:-2] + x[0:-3]))


def _pluck_cents(f0, **kw):
    y = dsp.pluck(f0, 1.0, f_s, t60=1.5, rng=np.random.default_rng(0), **kw)
    seg = y[2000:20000] # Pitch = 1st autocorrelation peak
    ac = np.correlate(seg, seg[:9000], "valid")
    lo, hi = int(f_s/(f0*1.1)), int(f_s/(f0*0.9))
    lag = lo + np.argmax(ac[lo:hi])

    a, b, c = ac[lag-1], ac[lag], ac[lag+1]
    lag = lag + 0.5*(a-c)/(a- 2*b + c)
    return 1200*np.log2(f_s/lag/f0)


def test_pluck_pitch():
    """Plucked strings land within 3 cents of the target, from A2 up to C7.
    (Without tuning, integer loop lengths miss by up to ~40 cents at the top.)"""
    for f0 in (110.0, 261.63, 880.0, 1174.66, 1318.51, 2093.0):
        assert abs(_pluck_cents(f0)) < 3, (f0, _pluck_cents(f0))
    worst_untuned = max(abs(_pluck_cents(440*2**((m-69)/12), tune=False)) for m in range(60, 98))
    assert worst_untuned > 10    


def test_pluck_release_fades_tail():
    """`release` fades a note that the score cuts short, so it never clicks"""
    y = dsp.pluck(440.0, 0.3, f_s, t60=3.0, release=0.03, rng=np.random.default_rng(0))
    assert abs(y[-1]) < 1e-6 and np.max(np.abs(y[-100:])) < 0.02
    assert len(y) == int(0.3*f_s)


def test_itd_matches_head_width():
    """Verify interaural time difference matches the expected delay from head width."""
    t = np.arange(f_s)/f_s
    x = np.random.default_rng(3).standard_normal(f_s)

    # Place source far to the right, ~90 degrees
    px, py = np.full(f_s, 20.0), np.zeros(f_s) + 0.01
    y = propagate(
        x, px, py, f_s,
        Propagation(head_shadow=0, air_absorption=0)
    )

    # Cross-correlate ear signals to measure their relative arrival time
    xc = np.correlate(y[1000:20000, 0], y[1000:20000, 1], "full")
    lag = np.argmax(xc)-(19000-1)

    expected = HEAD/C_SOUND*f_s # ~22.5 samples
    assert abs(abs(lag)-expected)<2.5, (lag, expected)

    # Right ear (channel 1) should receive sound first
    assert np.argmax(np.abs(y[:, 1])) <= np.argmax(np.abs(y[:, 0]))


def test_doppler_flyby():
    """Verify flyby motion shifts pitch up when approaching and down when receding."""
    N = 4*f_s
    t = np.arange(N)/f_s
    x = np.sin(2*np.pi*1000*t)
    px, py = Flyby(-30, 2, 30, 2, duration=4.0)(t)
    y = propagate(x, px, py, f_s, Propagation(doppler=1.0))[:, 0]
    f_in = dominant_freq(y[int(0.3*f_s):int(1.0*f_s)])
    f_out = dominant_freq(y[int(3.0*f_s):int(3.7*f_s)])
    assert f_in > 1000*1.03 and f_out < 1000*0.97, (f_in, f_out)

    y0 = propagate(x, px, py, f_s, Propagation(doppler=0.0))[:, 0]
    assert abs(dominant_freq(y0[int(0.3*f_s):int(1.0*f_s)])-1000) < 15


def test_fdn_t60():
    """Verify FDN decay matches the target T60 and damping shortens the reverb tail."""
    for t60 in (1.0, 2.5):
        imp = np.r_[1.0, np.zeros(int(1.5*t60*f_s))]
        h = dsp.fdn_reverb(imp, t60, damping=0.0, fs=f_s)

        # Schroeder integral: remaining energy from each time point onward
        e = np.cumsum((h**2).sum(axis=1)[::-1])[::-1]
        db = 10*np.log10(e/e[0] + 1e-30)
        i5, i25 = np.argmax(db < -5), np.argmax(db < -25)

        # Extrapolate the measured 20 dB decay slope to estimate T60.
        measured = 3.0*(i25-i5)/f_s
        assert 0.7*t60 < measured < 1.3*t60, (t60, measured)

    # Damping should reduce the energy remaining after one second.
    imp = np.r_[1.0, np.zeros(int(3*f_s))]
    assert (dsp.fdn_reverb(imp, 2.0, 0.45)[f_s:]**2).sum() < (
            dsp.fdn_reverb(imp, 2.0, 0.0)[f_s:]**2).sum()


def test_ping_pong_alternates():
    """Verify ping-pong echoes alternate between stereo channels with decreasing feedback."""
    x = np.zeros((f_s, 2))
    x[0, 0] = 1.0
    y = dsp.ping_pong(x, 4410, 0.8)
    assert np.isclose(y[4410, 1], 0.8) and np.isclose(y[8820, 0], 0.64)
    assert abs(y[4410, 0]) < 1e-12


def test_showcase_scene_and_catalog():
    """The full composition is the first example scene; its instruments and parts are
    catalog sounds, and the scene uses only sounds the catalog can make"""
    import composition as C
    from echo import showcase, webui

    p = webui.PRESETS[0]
    assert p["id"] == "composition" and p["master"] and len(p["sources"]) <= webui.MAX_SOURCES
    ids = {k["id"] for k in webui.KINDS}
    assert all(s["kind"] in ids for s in p["sources"])
    assert {"part_lead", "part_cloud", "part_riser", "part_harp"} <= ids
    # "Build your own": one group, one card per unique instrument ("inst_*", a pure clip). The
    # full-length parts the scene is built from ("part_*") and the alternate takes are hidden.
    shown = [k for k in webui.KINDS if not k.get("hidden")]
    assert {k["group"] for k in shown} == {showcase.GROUP} and len(shown) == len({k["label"] for k in shown})
    assert not any(k["id"].startswith("part_") for k in shown)
    assert {k["id"] for k in shown if k["id"].startswith("inst_")} == {"inst_" + i["id"] for i in showcase.INSTRUMENTS}
    assert {"part_octave_horn", "part_guitar_r", "part_tremolo"} <= {k["id"] for k in webui.KINDS if k.get("hidden")}
    # the keyframes come from the same tables composition.build_scene() uses
    lead = next(s for s in p["sources"] if s["kind"] == "part_lead")
    assert [pt[1] for pt in lead["automation"]["gain"]] == [v for _, v in C.GAIN_BARS["lead"]]
    cloud = next(s for s in p["sources"] if s["kind"] == "part_cloud")
    assert abs(cloud["start"] - 20*C.BAR) < 1e-6 and len(cloud["path"]) > 50


def test_web_panel_backend():
    """Verify demo presets build and render audible stereo, and invalid inputs are handled safely"""
    from echo import webui

    for p in webui.PRESETS:
        st = {
            "length": 3,
            "room": p["room"],
            "reverb": {**p["reverb"], "t60": 0.5},
            "delay": p["delay"],
            "automation": p.get("automation", {}),
            "sources": [dict(s, id=str(i)) for i, s in enumerate(p["sources"])]
        }

        sc = webui.scene_paths(st)
        assert len(sc["paths"]) == len(p["sources"])
        assert all(
            len(v["x"]) == len(v["y"]) >= 300
            for v in sc["paths"].values()
        )

        e, length = webui.build_echo(st)
        out = e.render(length)

        assert out.samples.shape[1] == 2 and out.peak_amplitude > 0.1, p["id"]

    # Invalid inputs should be clamped or replaced rather than causing errors
    m = webui.build_motion({
        "motion": "Orbit",
        "radius": "nan",
        "speed": 99,
        "x": "oops"
    })
    assert m.speed == 2 and m.cx == 0


def test_speed():
    """Verify core DSP routines process 20 seconds of audio within the performance budget."""
    x = rng.standard_normal(20*f_s)

    t0 = time.time()
    dsp.fdn_reverb(x, 2.5)
    dsp.fractional_delay(x, np.full(len(x), 100.3))
    dsp.one_pole(x, 0.3)

    dt = time.time()-t0
    assert dt < 10, dt
    print(f"   20 s of FDN + delay read + one-pole: {dt:.2f} s")


# --------------------------------------------------------------------------- #
# Parameter automation
# --------------------------------------------------------------------------- #

def _raises(exc, fn):
    """True if calling fn() raises exc"""
    try:
        fn()
    except exc:
        return True
    return False


def _dry_scene(audio, **kw):
    """Scene with room, reverb and delay off, so only the source path is heard"""
    e = Echo()
    e.room.enabled = e.reverb.enabled = e.delay.enabled = False
    e.add_source(audio, "src", **kw)
    return e


def test_curve_interpolation():
    """Verify Curve holds its ends, interpolates linearly and with smoothstep, and handles jumps"""
    c = Curve([(1, 0), (3, 10)])
    assert np.allclose(c(np.array([0.0, 1.0, 2.0, 3.0, 5.0])), [0, 0, 5, 10, 10])
    assert c(2.0) == 5.0                               # scalar in, scalar out

    # smoothstep(u) = 3u^2 - 2u^3: 0.5 at u = 0.5, 3/16 - 2/64 = 0.15625 at u = 0.25
    s = Curve([(1, 0), (3, 10)], "smoothstep")
    assert np.isclose(s(2.0), 5.0) and np.isclose(s(1.5), 10*0.15625)
    eps = 1e-3                                         # zero slope at the keyframes
    assert s(1 + eps) < 0.01*c(1 + eps) and s(3 - eps) > 10 - 0.01*(10 - c(3 - eps))

    # a keyframe's own shape applies to the segment that starts there
    m = Curve([(0, 0, "smoothstep"), (2, 10), (4, 30)])
    assert np.isclose(m(0.5), 10*0.15625) and np.isclose(m(3.0), 20.0)

    # unsorted input is sorted; equal times make a jump to the later keyframe
    j = Curve([(2, 5), (0, 0), (1, 1), (1, 4)])
    assert np.allclose(j(np.array([0.5, 1.0, 1.5, 9.0])), [0.5, 4.0, 4.5, 5.0])
    assert np.allclose(Curve([(0, 0), (1, 1), (1, 2)])(np.array([0.5, 1.0, 2.0])), [0.5, 2.0, 2.0])
    assert np.allclose(Curve([(3, 7)])(np.array([0.0, 9.0])), 7.0)

    # a lone step: first value before it, last value from that instant on
    step = Curve([(2, 0), (2, 1)])
    assert np.allclose(step(np.array([0.0, 1.999, 2.0, 3.0])), [0, 0, 1, 1])
    lead = Curve([(0, 0), (0, 5), (4, 9)])
    assert np.allclose(lead(np.array([-1.0, 0.0, 2.0, 4.0, 6.0])), [0, 5, 7, 9, 9])


def test_automation_validation():
    """Verify bad keyframes, unknown parameter names and non-finite curve output are rejected"""
    assert _raises(ValueError, lambda: Curve([]))
    assert _raises(ValueError, lambda: Curve([(0, 1)], "cubic"))
    assert _raises(ValueError, lambda: Curve([(0, 1, "cubic")]))
    assert _raises(ValueError, lambda: Curve([(0, float("nan"))]))
    assert _raises(ValueError, lambda: Curve([(0, 1, "linear", 4)]))

    tone = np.sin(2*np.pi*200*np.arange(f_s)/f_s)
    assert _raises(ValueError, lambda: Echo().add_source(tone, automation={"gian_db": Curve([(0, 0)])}))
    assert _raises(TypeError, lambda: Echo().add_source(tone, automation={"gain_db": 3.0}))

    e = _dry_scene(tone, automation={"send": lambda t: np.full_like(t, np.nan)})
    assert _raises(ValueError, lambda: e.render(1.0))
    e = _dry_scene(tone)
    e.automation = {"time": Curve([(0, 0.3)])}        
    assert _raises(ValueError, lambda: e.render(1.0))


def test_gain_automation_follows_curve():
    """Verify an automated gain_db shapes the rendered level as the curve says, within 0.25 dB"""
    tone = np.sin(2*np.pi*200*np.arange(f_s)/f_s)      
    prop = Propagation(air_absorption=0, head_shadow=0)
    g = Curve([(1.0, -30.0), (7.0, 0.0)])              
    a = _dry_scene(tone, motion=Static(0, 1), prop=prop, automation={"gain_db": g}
                   ).render(8.0, normalize=False).samples[:, 0]
    r = _dry_scene(tone, motion=Static(0, 1), prop=prop).render(8.0, normalize=False).samples[:, 0]

    w = f_s//10                                    
    for k in range(5, 75):
        seg = slice(k*w, (k + 1)*w)
        measured = 20*np.log10(np.sqrt(np.mean(a[seg]**2))/np.sqrt(np.mean(r[seg]**2)))
        assert abs(measured - float(g((k + 0.5)*0.1))) < 0.25, (k, measured)


def test_send_automation():
    """Verify automated reverb send matches a fixed send when constant and is causal when stepped"""
    def scene(send, auto=None):
        e = Echo()
        e.room.enabled = False
        e.reverb = ReverbSettings(t60=1.0)
        e.delay.enabled = False
        e.add_source(sources.noise_bursts([0.5*i for i in range(12)], length=0.05), "ticks",
                     motion=Static(0, 2), send=send, automation=auto or {})
        return e.render(5.0, normalize=False).samples

    fixed = scene(0.4)
    assert np.allclose(fixed, scene(0.0, {"send": Curve([(0, 0.4)])}), atol=1e-9)
    off = scene(0.0)
    step = scene(0.0, {"send": Curve([(2.0, 0.0), (2.0, 1.0)])})
    pre = int(2.0*f_s)
    assert np.abs(step[:pre] - off[:pre]).max() < 1e-9
    assert np.abs(step[pre:] - off[pre:]).max() > 1e-3


def test_keyframe_paths():
    """Verify KeyframePath and PolarPath hit their keyframes, ease correctly and hold the ends"""
    p = KeyframePath.from_points([(0, -4, 2), (2, 4, 2), (4, 4, 8)])
    x, y = p(np.array([0.0, 1.0, 2.0, 3.0, 9.0]))
    assert np.allclose(x, [-4, 0, 4, 4, 4]) and np.allclose(y, [2, 2, 2, 5, 8])

    s = KeyframePath.from_points([(0, 0, 0), (1, 1, 0)], "smoothstep")
    assert np.isclose(s(np.array([0.25]))[0][0], 0.15625)

    q = PolarPath(distance=3.0, azimuth=Curve([(0, 0), (2, 90)]))
    qx, qy = q(np.array([0.0, 1.0, 2.0]))
    assert np.allclose(qx, [0, 3*np.sin(np.pi/4), 3]) and np.allclose(qy, [3, 3*np.cos(np.pi/4), 0])

    two = PolarPath(distance=2.0, azimuth=Curve([(0, 0), (4, 720)]))
    tx, ty = two(np.array([0.0, 0.5, 1.0, 2.0, 4.0]))
    assert np.allclose(tx, [0, 2, 0, 0, 0], atol=1e-9) and np.allclose(ty, [2, 0, -2, 2, 2], atol=1e-9)


def test_polar_sweep_pans_left_to_right():
    """Verify a source swept from azimuth 270 to 450 (left, ahead, right) moves its level from the left ear to the right"""
    noise = 0.3*np.random.default_rng(5).standard_normal(f_s)
    e = _dry_scene(noise, motion=PolarPath(3.0, Curve([(0, 270), (4, 450)])))
    y = e.render(4.0, normalize=False).samples
    rms = lambda v: np.sqrt(np.mean(v**2))
    early, late = slice(0, f_s//2), slice(int(3.5*f_s), int(3.98*f_s))
    assert rms(y[early, 0]) > 1.3*rms(y[early, 1])
    assert rms(y[late, 1]) > 1.3*rms(y[late, 0])


def test_doppler_automation():
    """Verify per-sample Doppler equals the scalar case, bends pitch only while on, and never clicks"""
    N = 4*f_s
    t = np.arange(N)/f_s
    x = np.sin(2*np.pi*1000*t)
    px, py = Flyby(-30, 2, 30, 2, duration=4.0)(t)

    y1 = propagate(x, px, py, f_s, Propagation(doppler=1.7))
    y2 = propagate(x, px, py, f_s, Propagation(), doppler=np.full(N, 1.7))
    assert np.abs(y1 - y2).max() < 1e-6

    d = Curve([(1.2, 0.0), (1.3, 1.0)])
    y = propagate(x, px, py, f_s, Propagation(), doppler=d(t))[:, 0]
    assert abs(dominant_freq(y[int(0.3*f_s):int(1.0*f_s)]) - 1000) < 15
    assert dominant_freq(y[int(3.0*f_s):int(3.7*f_s)]) < 1000*0.97

    step = np.where(t < 2.0, 0.0, 3.0)
    flat = Propagation(rolloff=0, air_absorption=0, head_shadow=0)
    q = propagate(x, px, py, f_s, flat, doppler=step)[:, 0]
    assert np.abs(np.diff(q)).max() < 0.2


def test_ping_pong_time_varying_feedback():
    """Verify ping_pong accepts per-sample feedback gains and stays exact"""
    M = 4410
    x = np.zeros((f_s, 2))
    x[0, 0] = 1.0
    assert np.allclose(dsp.ping_pong(x, M, np.full(f_s, 0.8)), dsp.ping_pong(x, M, 0.8))

    g = np.full(f_s, 0.8)
    g[M] = 0.5                                        
    y = dsp.ping_pong(x, M, g)
    assert np.isclose(y[M, 1], 0.5) and np.isclose(y[2*M, 0], 0.5*0.8)


def test_delay_feedback_automation_and_tail():
    """Verify delay feedback automation cuts the echoes when it reaches zero and sizes the tail"""
    def scene(curve=None):
        e = Echo()
        e.room.enabled = e.reverb.enabled = False
        e.delay = DelaySettings(enabled=True, time=0.25, feedback=0.8, level_db=0.0)
        if curve is not None:
            e.automation = {"delay_feedback": curve}
        e.add_source(sources.noise_bursts([0.1], length=0.02), "click",
                     motion=Static(0, 2), loop=False)
        return e

    e = scene(Curve([(0.0, 0.8), (0.7, 0.8), (0.7, 0.0)]))
    y = e.render(2.0, normalize=False).samples
    energy = lambda a, b: float((y[int(a*f_s):int(b*f_s)]**2).sum())
    assert energy(0.6, 0.65) > 1e-3 and energy(0.85, 1.0) < 1e-9
    a = scene().render(2.0, normalize=False).samples
    b = scene(Curve([(0, 0.8)])).render(2.0, normalize=False).samples
    assert a.shape == b.shape and np.allclose(a, b, atol=1e-9)


    assert scene(Curve([(0, 0.8), (1, 0.0)]))._tail_seconds(2.0) == 0.0
    assert scene(Curve([(0, 0.0), (1, 0.9)]))._tail_seconds(2.0) > 5.0


def test_constant_curves_equal_fixed_values():
    """Verify automating gain, send and Doppler with constant curves renders the same as fixed values"""
    def scene(auto):
        e = Echo()
        e.room = Room(width=14, depth=11)
        e.reverb = ReverbSettings(t60=0.8)
        e.delay = DelaySettings(enabled=True, time=0.2, feedback=0.5)
        notes = sources.pluck_line([(0, "A3", 1.0), (0.5, "E4", 1.0)])
        kw = dict(gain_db=-4.0, send=0.4, prop=Propagation(doppler=1.7))
        if auto:
            e.automation = {"delay_feedback": Curve([(0, 0.5)])}
            kw["automation"] = {"gain_db": Curve([(0, -4.0)]), "send": Curve([(0, 0.4)]),
                                "doppler": Curve([(0, 1.7)])}
        e.add_source(notes, "s", motion=Flyby(-8, 2, 8, 2, duration=2.5), **kw)
        return e.render(3.0, normalize=False).samples

    fixed, auto = scene(False), scene(True)
    assert fixed.shape == auto.shape and np.abs(fixed - auto).max() < 1e-5


def test_web_automation_json():
    """Verify the panel's automation JSON builds curves and keyframed paths, and junk entries are ignored"""
    from echo import webui

    st = {
        "length": 4,
        "room": {"enabled": False}, "reverb": {"enabled": False}, "delay": {"enabled": True},
        "automation": {"delay_feedback": [[0, 0.2], [2, 5.0]]},            
        "sources": [{
            "kind": "ticks", "id": "a", "motion": "Static", "x": 0, "y": 3,
            "path": [[0, -3, 2], [2, 3, 2, "smoothstep"], ["bad"], [1, "nan", 0]],
            "automation": {"gain": [[0, -20], [2, 0]], "send": "oops", "doppler": [[0, 2]]},
        }],
    }
    e, length = webui.build_echo(st)
    src = e.sources[0]
    assert set(src.automation) == {"gain_db", "doppler"}                
    assert np.isclose(src.automation["gain_db"](1.0), -10.0)
    assert np.isclose(e.automation["delay_feedback"](2.0), 0.95)

    xs = webui.scene_paths(st)["paths"]["a"]["x"]
    assert len(xs) >= 300 and abs(xs[0] + 3) < 1e-6 and abs(xs[-1] - 3) < 1e-6
    out = e.render(length)
    assert out.samples.shape[1] == 2 and out.peak_amplitude > 0.1

    m = webui.build_motion({"motion": "Static", "x": 1, "y": 2, "path": "oops"})
    assert (m.x, m.y) == (1, 2)
    assert webui.build_source_automation({"automation": {"gain": [[0, "x"]], "send": None}}) == {}
    assert webui.build_scene_automation({"automation": 7}) == {}


# GRANULAR SYNTHESIS
def _tone(f, seconds=2.0):
    return np.sin(2*np.pi*f*np.arange(int(seconds*f_s))/f_s)


def test_granular_rate_and_pitch():
    """rate=1 keeps the source pitch and rate=2 moves it up an octave (grains blur the peak by ~1/grain)"""
    from echo.granular import granulate
    one = granulate(_tone(440), 2.0, grain_ms=100, density=60, rate=1.0, position_jitter=0.0)
    two = granulate(_tone(440), 2.0, grain_ms=100, density=60, rate=2.0, position_jitter=0.0)
    assert abs(dominant_freq(one) - 440) < 15, dominant_freq(one)
    assert abs(dominant_freq(two) - 880) < 30, dominant_freq(two)


def test_granular_position_follows_time():
    """Position can be a function of time: a sweep from a 300 Hz region to a 1200 Hz region is audible"""
    from echo.granular import granulate
    x = np.concatenate([_tone(300, 1.0), _tone(1200, 1.0)])
    y = granulate(x, 2.0, grain_ms=40, density=80, position=Curve([(0, 0.1), (2, 0.9)]), position_jitter=0.0)
    assert dominant_freq(y[:f_s//2]) < 600 < dominant_freq(y[-f_s//2:])


def test_granular_level_and_repeatability():
    """Density changes the texture, not the loudness; the same seed gives the same output"""
    from echo.granular import granulate
    x = rng.uniform(-1, 1, 2*f_s)
    sparse = granulate(x, 3.0, grain_ms=50, density=20, scatter="regular")
    dense = granulate(x, 3.0, grain_ms=50, density=200, scatter="regular")
    r = np.sqrt(np.mean(dense**2))/np.sqrt(np.mean(sparse**2))
    assert 0.3 < r < 3.0, r
    a = granulate(x, 1.0, seed=3, pitch_spread=2.0)
    assert np.array_equal(a, granulate(x, 1.0, seed=3, pitch_spread=2.0))
    assert not np.array_equal(a, granulate(x, 1.0, seed=4, pitch_spread=2.0))
    for bad in (dict(seconds=0), dict(seconds=1.0, scatter="grid")):
        try:
            granulate(x, **bad)
        except ValueError:
            continue
        raise AssertionError(f"expected ValueError for {bad}")


def test_granular_pitch_set():
    """With pitches=[0, 12] every grain is the original or an octave up, so nothing lands in between"""
    from echo.granular import granulate
    y = granulate(_tone(440), 4.0, grain_ms=100, density=60, pitches=[0, 12], position_jitter=0.0, seed=2)
    X = np.abs(np.fft.rfft(y*np.hanning(len(y))))
    f = np.fft.rfftfreq(len(y), 1/f_s)
    band = lambda lo, hi: X[(f >= lo) & (f < hi)].max()
    assert band(400, 480) > 4*band(560, 760) and band(820, 940) > 4*band(560, 760)


def test_granular_source_in_echo_and_panel():
    """A grain cloud works as an ECHO source (library) and as a control-panel sound (backend)"""
    from echo import grain_cloud, webui
    cloud = grain_cloud(sources.pluck_line([(0, "A3", 2.0)], t60=2.0), 3.0, density=40)
    e = Echo()
    e.add_source(cloud, "cloud")
    out = e.render(3.0)
    assert out.samples.shape[1] == 2 and out.peak_amplitude > 0.1

    st = {"length": 3, "reverb": {"t60": 0.5},
          "sources": [{"id": "g", "kind": "grains", "motion": "Orbit", "gms": 30, "gdens": 100, "gpos": 0.5}]}
    e2, length = webui.build_echo(st)
    out2 = e2.render(length)
    assert out2.samples.shape[1] == 2 and out2.peak_amplitude > 0.1

    a1, _ = webui.make_audio("grains", "", {"gdens": 10})
    a2, _ = webui.make_audio("grains", "", {"gdens": 150})
    assert not np.array_equal(a1.samples, a2.samples)


# ORCHESTRA

def centroid_cents(y, f0, width=60.0, fs=f_s, t0=0.4):
    """Power-weighted mean pitch of the partial near f0, in cents from f0"""
    seg = y[int(t0*fs):]
    X = np.abs(np.fft.rfft(seg*np.hanning(len(seg)), 16*len(seg)))**2
    F = np.fft.rfftfreq(16*len(seg), 1/fs)
    c = 1200*np.log2(np.maximum(F, 1e-9)/f0)
    m = np.abs(c) < width
    return float(np.sum(c[m]*X[m])/np.sum(X[m]))


def test_instruments_in_tune():
    """Every pitched voice is centred on its MIDI note (vibrato and detune average out)"""
    from echo import instruments as ins
    for name, notes in (("lead", (57, 69, 81)), ("violin", (57, 69, 81)),
                        ("horn", (45, 57, 69)), ("cello", (36, 48, 60)),
                        ("flute", (72, 84, 96)), ("bass_note", (40, 46, 52))):
        for m in notes:
            y = getattr(ins, name)(m, 3.0)
            err = centroid_cents(y, float(ins.midi_to_hz(m)))
            assert abs(err) < 2.5, (name, m, err)
    y = ins.pad_chord([57, 60, 64], 3.0)
    for m in (57, 60, 64):
        assert abs(centroid_cents(y, float(ins.midi_to_hz(m)), width=40)) < 4, m


def test_new_voices_in_tune():
    """Guitar (distorted), choir and spiccato strings are centred on their notes"""
    from echo import instruments as ins
    for m in (40, 45, 50):
        y = ins.guitar(m, 2.0, power=False, seed=3)
        assert abs(centroid_cents(y, float(ins.midi_to_hz(m)), t0=0.05)) < 5, ("guitar", m)
    for m in (57, 64, 69):
        y = ins.choir(m, 3.0)
        assert abs(centroid_cents(y, float(ins.midi_to_hz(m)))) < 5, ("choir", m)
    for m in (60, 72):
        y = ins.spiccato(m, 0.6)
        assert abs(centroid_cents(y, float(ins.midi_to_hz(m)), t0=0.0)) < 4, ("spiccato", m)
    y = ins.guitar(45, 2.0, power=True, seed=3)
    X = np.abs(np.fft.rfft(y[2000:]*np.hanning(len(y)-2000), 8*len(y))); F = np.fft.rfftfreq(8*len(y), 1/f_s)
    for m in (45, 52, 57):
        f = float(ins.midi_to_hz(m)); band = (F > f*0.985) & (F < f*1.015)
        assert X[band].max() > 0.05*X.max(), m


def test_harp_is_sparse_and_audible():
    """The continuous 16th-note harp (inaudible 'windchime' shimmer) is gone"""
    import composition as C
    ev = C.build_events()
    assert len(ev["arp_a"]) < 150
    assert "arp_b" not in ev
    sc = C.build_scene()
    assert next(s for s in sc.sources if s.name == "harp").gain_db >= -8


def test_seventh_chords_are_safe():
    """Pad/choir 7ths are the key's own 7th and never a semitone from a melodic note"""
    import composition as C
    from echo import seventh_pc
    tl = C.build_timeline()
    ev = C.build_events(tl)
    assert len(ev["sev"]) >= 20
    for s0, pc in ev["sev"].items():
        assert pc == seventh_pc(tl.at(s0 + 0.01), tl.key_at(s0 + 0.01))
        s1 = tl.end_of(s0 + 0.01)
        for part in ("lead", "harmony", "flute"):
            for t, kw in ev[part]:
                if s0 - 1e-6 <= t < s1 - 1e-6:
                    assert (kw["midi"] - pc) % 12 not in (1, 11), (part, t)


def test_no_scale_runs():
    import composition as C
    assert "runs" not in C.build_events()
    assert not any(s.name == "string runs" for s in C.build_scene().sources)


def test_scale_run_and_layers():
    from echo import Chord, Key, scale_run
    k = Key(9, True)
    run = scale_run(60, 8, k, Chord(4), up=True)
    assert run[0] == 60 and len(run) == 8 and run == sorted(run)
    assert all(k.contains(m) or Chord(4).contains(m) for m in run)
    assert all(b - a in (1, 2, 3) for a, b in zip(run, run[1:]))
    import composition as C
    ev = C.build_events()
    chorus3 = [t for t, _ in ev["drums"] if 32*C.BAR <= t < 33*C.BAR]
    chorus1 = [t for t, _ in ev["drums"] if 12*C.BAR <= t < 13*C.BAR]
    assert len(chorus3) > len(chorus1) + 3                          


def test_vibrato_is_zero_mean():
    """Vibrato fading in must not push the note sharp (it did with a 1-cos phase term)"""
    from echo import instruments as ins
    y = ins.saw(440.0, 2*f_s, f_s, vib_hz=5.0, vib_depth=0.01, vib_delay=0.2)
    assert abs(centroid_cents(y, 440.0, width=80)) < 1.0


def test_tuned_percussion():
    """Kick, tom and impact settle on the MIDI pitch they are given"""
    from echo import instruments as ins
    for name, pitch, lo_s in (("tom", 55, 0.18), ("impact", 35, 0.45), ("kick", 33, 0.2)):
        hit = ins.drum_hit(name, 1.0, 0, pitch=pitch)
        seg = hit[int(lo_s*f_s):int((lo_s+0.15)*f_s)]
        f = dominant_freq(seg)
        want = float(ins.midi_to_hz(pitch))
        assert abs(1200*np.log2(f/want)) < 60, (name, f, want)  
    assert np.array_equal(ins.drum_hit("snare", 1.0, 3), ins.drum_hit("snare", 1.0, 3, pitch=40))


def test_theory_chords_and_harmony():
    from echo import Chord, Key, Timeline, harmonize
    from echo import theory
    am, e = Chord(9, True), Chord(4)
    assert am.pcs == (9, 0, 4) and e.pcs == (4, 8, 11)          
    assert am.voice(55) == [57, 60, 64, 69] and am.bass_root() == 45
    assert am.nearest(86) == 88 and am.nearest(80, 70, 90) == 81   
    assert all(am.contains(m) for m in am.tones(40, 90))
    for midi in range(60, 90):
        for ch in (am, e, Chord(7), Chord(5)):
            h = harmonize(midi, ch)
            assert h is None or (ch.contains(h) and 55 <= h <= 96 and h != midi)
    k = Key(9, True)
    assert k.scale_pcs == (9, 11, 0, 2, 4, 5, 7)               # A B C D E F G

    tl = Timeline()
    tl.add(0, 1, am, k); tl.add(1, 2, e, k)
    assert tl.at(0.5) == am and tl.at(1.0) == e and tl.end_of(0.2) == 1
    assert abs(tl.clip(0.8, 1.0) - 0.2) < 1e-9 and abs(tl.clip(0.8, 1.0, ring=0.1) - 0.3) < 1e-9
    try:
        tl.add(1.5, 3, am, k)
        raise AssertionError("overlap accepted")
    except ValueError:
        pass


def test_audit_catches_the_original_bug():
    """The original diatonic_third used C-natural-minor's pitch classes and ignored the chord"""
    from echo import theory
    import composition as C
    tl = C.build_timeline()
    wrong_scale = [0, 2, 3, 5, 7, 8, 10]

    def bad_third(midi, shift=0):
        base = midi - shift
        pc = base % 12
        if pc not in wrong_scale:
            return None
        degree = wrong_scale.index(pc)
        nxt = wrong_scale[(degree + 2) % 7]
        target = 12*(base//12) + nxt
        if nxt <= pc:
            target += 12
        return target + shift

    notes = []
    for b, midi, beats in C.MEL["chorus"]:
        t = 24*C.BAR + b*C.BEAT
        h = bad_third(midi + 2, 2)
        if h is not None and beats >= 0.75:
            notes.append((t, beats*C.BEAT, h))
    assert len(theory.audit(notes, tl, "chord")) >= len(notes)//2


def test_composition_parts_follow_the_chords():
    """Every part's every note is a tone of the chord sounding then; melody is in key"""
    import composition as C
    tl = C.build_timeline()
    ev = C.build_events(tl)
    report = C.audit_events(ev, tl)
    for part, problems in report.items():
        assert not problems, (part, problems[:3])
    assert all(len(ev[p]) > 0 for p in ("harmony", "flute", "horns", "cello", "bass",
                                        "arp_a", "pad", "lead", "lead2",
                                        "guitar", "choir", "ostinato", "trem"))


def test_composition_melody_and_cadence():
    import composition as C
    from echo import Chord
    tl = C.build_timeline()
    ev = C.build_events(tl)
    verse = [kw["midi"] for t, kw in ev["lead"] if 4*C.BAR <= t < 12*C.BAR]
    assert verse == [m for _, m, _ in C.MEL["verse"]]
    chorus1 = [kw["midi"] for t, kw in ev["lead"] if 12*C.BAR <= t < 20*C.BAR]
    assert chorus1 == [m for _, m, _ in C.MEL["chorus"]]
    assert tl.at(40*C.BAR + 0.1) == Chord(11, True)
    assert tl.at(41*C.BAR + 0.1) == Chord(7)
    assert tl.at(42*C.BAR + 0.1) == Chord(4, True)
    assert tl.at(43*C.BAR + 0.1) == Chord(6)
    assert tl.at(44*C.BAR + 0.1) == Chord(11, True)
    assert tl.end_of(44*C.BAR + 0.1) >= 46*C.BAR             
    t_last, kw_last = ev["lead"][-1]
    assert kw_last["midi"] % 12 == 11 and abs(t_last - 44*C.BAR) < 1e-6  
    assert kw_last["dur"] > 6*C.BEAT                          
    assert ev["lead"][-2][1]["midi"] % 12 == 10              
    final_horns = sorted(kw["midi"] for t, kw in ev["horns"] if t >= 44*C.BAR - 1e-6)
    assert final_horns == [50, 54, 59, 62, 66, 71, 74]        
    final_bass = [kw["midi"] for t, kw in ev["bass"] if t >= 44*C.BAR - 1e-6]
    assert all(m % 12 == 11 for m in final_bass)
    hits = [(t, kw["kind"]) for t, kw in ev["drums"] if abs(t - 44*C.BAR) < 1e-6]
    assert ("impact" in [k for _, k in hits]) and ("crash" in [k for _, k in hits])

    for t, kw in ev["drums"]:
        if kw["pitch"] is None:
            continue
        if kw["kind"] in ("kick", "impact"):
            assert kw["pitch"] % 12 == tl.key_at(t).tonic, (t, kw)
        elif kw["kind"] == "tom":
            assert tl.at(t).contains(kw["pitch"]), (t, kw)


def test_harmony_line_is_smooth_and_clean():
    """Voice-led harmony: chord tones, modest leaps, no parallel fifths/octaves, not shrill"""
    import composition as C
    tl = C.build_timeline()
    ev = C.build_events(tl)
    mel = {round(t, 6): kw["midi"] for t, kw in ev["lead"]}
    pairs = [(mel[round(t, 6)], kw["midi"]) for t, kw in ev["harmony"]]
    assert len(pairs) > 100
    leaps = [abs(b[1] - a[1]) for a, b in zip(pairs, pairs[1:])]
    assert sum(leaps)/len(leaps) < 3.2, sum(leaps)/len(leaps)
    for (m0, h0), (m1, h1) in zip(pairs, pairs[1:]):
        if m0 != m1 and (m0 - h0) % 12 == (m1 - h1) % 12 and (m0 - h0) % 12 in (0, 7):
            raise AssertionError(("parallel perfect interval", m0, h0, m1, h1))
    assert max(h for _, h in pairs) <= 80
    below = sum(1 for m, h in pairs if h < m)
    assert below/len(pairs) > 0.6                             


def test_voice_lead_moves_little():
    from echo import Chord, voice_lead
    prev = voice_lead(None, Chord(5), 55, 72)                    
    nxt = voice_lead(prev, Chord(7), 55, 72)                     
    assert sorted(m % 12 for m in nxt) == [2, 7, 11]
    assert sum(abs(a - b) for a, b in zip(sorted(prev), nxt)) <= 6


def test_registers_not_shrill():
    import composition as C
    ev = C.build_events()
    assert max(kw["midi"] for _, kw in ev["lead"]) <= 88
    assert max(kw["midi"] for _, kw in ev["flute"]) <= 86
    assert max(kw["midi"] for _, kw in ev["harmony"]) <= 80


def test_melody_steps_back_in_second_half():
    """The lead's automated gain drops through the piece so other parts are audible"""
    import composition as C
    scene = C.build_scene()
    lead = next(s for s in scene.sources if s.name == "lead")
    g = lead.automation["gain_db"]
    assert g(8*C.BAR) > g(28*C.BAR) + 4 and g(8*C.BAR) > g(36*C.BAR) + 4


def test_bridge_cloud_follows_the_chords():
    """The generated cloud source plays F, G, F, E in the bridge bars, not one fixed chord"""
    import composition as C
    from echo import grain_cloud, Curve
    tl = C.build_timeline()
    n_b = 4*C.BAR
    cloud = grain_cloud(C.cloud_source(None, tl), n_b, fs=f_s,
                        grain_ms=60, density=60, position=C.cloud_position(),
                        position_jitter=0.01, pitches=[-12, 0, 0, 12], seed=7)
    x = np.asarray(cloud.samples[:, 0], dtype=np.float64)
    for k in range(4):
        seg = x[int(k*C.BAR*f_s):int((k+1)*C.BAR*f_s)]
        S = np.abs(np.fft.rfft(seg*np.hanning(len(seg)), 8*len(seg)))**2
        F = np.fft.rfftfreq(8*len(seg), 1/f_s)
        m = (F > 60) & (F < 500)         
        pcs = np.round(69 + 12*np.log2(F[m]/440)).astype(int) % 12
        energy = np.array([S[m][pcs == p].sum() for p in range(12)])
        chord = tl.at(20*C.BAR + (k + 0.5)*C.BAR)
        assert set(np.argsort(-energy)[:3]) == set(chord.pcs), (k, chord.name)


def test_pitched_sources_have_no_doppler():
    """A moving pitched source must not bend its pitch: Doppler is off for all of them"""
    import composition as C
    scene = C.build_scene()
    for s in scene.sources:
        if s.name.startswith("riser"):
            continue
        assert s.prop.doppler == 0.0, s.name


# --------------------------------------------------------------------------- #
# Step 1: pure instrument clips and pre-rendered previews
# --------------------------------------------------------------------------- #

def test_pure_clip_removes_silence():
    """pure_clip keeps the sound, drops long silences, keeps short rests, and caps the length"""
    from echo import clips
    t = np.arange(int(1.5*f_s))/f_s
    tone = 0.5*np.sin(2*np.pi*440*t)
    gap = lambda s: np.zeros(int(s*f_s))
    x = np.concatenate([gap(2), tone, gap(3), tone, gap(2)])
    assert clips.silent_fraction(x) > 0.5
    c = clips.pure_clip(x, f_s, min_s=2.0)
    assert 2.9 < len(c)/f_s < 3.1, len(c)/f_s                       # two notes joined, no 3 s hole
    assert clips.silent_fraction(c) == 0 and np.abs(c).max() > 0.4
    assert abs(dominant_freq(c[f_s:2*f_s]) - 440) < 2

    short_rests = np.concatenate([gap(1), tone[:f_s//2], gap(0.2), tone[:f_s//2], gap(0.2), tone[:f_s//2], gap(1)])
    c = clips.pure_clip(short_rests, f_s, min_s=1.0)
    assert 1.85 < len(c)/f_s < 1.95                                 # 3 x 0.5 s + 2 x 0.2 s: rests under 0.35 s are rhythm, kept

    long = np.sin(2*np.pi*220*np.arange(30*f_s)/f_s)
    assert len(clips.pure_clip(long, f_s, max_s=10)) <= 10*f_s
    assert _raises(ValueError, lambda: clips.pure_clip(np.zeros(f_s), f_s))

    q = clips.loudness_normalize(rng.standard_normal(f_s)*0.01)
    assert abs(20*np.log10(np.sqrt(np.mean(q**2))) + 20) < 0.5
    assert np.abs(clips.loudness_normalize(np.r_[1.0, np.zeros(f_s)])).max() <= 10**(-1/20) + 1e-6


def test_instrument_cards_are_unique_and_pure():
    """Build your own: each instrument once, as a clip with no silent parts; the example scenes still work"""
    from echo import clips, showcase, webui
    shown = [k for k in webui.KINDS if not k.get("hidden")]
    labels = [k["label"] for k in shown]
    assert len(labels) == len(set(labels))
    parts = [i["part"] for i in showcase.INSTRUMENTS]
    assert len(parts) == len(set(parts))                            # no instrument cut from the same part twice
    by_id = {k["id"]: k for k in webui.KINDS}
    # the old built-in plucks, bass and cloud duplicate composition instruments: hidden, still usable by the scenes
    assert all(by_id[i].get("hidden") for i in ("arpeggio", "counter", "drone", "bells", "note", "bass", "grains"))
    assert all(s["kind"] in by_id for p in webui.PRESETS for s in p["sources"])
    for k in shown:
        a, _ = webui.make_audio(k["id"])
        x = np.asarray(a.as_mono().samples[:, 0], dtype=np.float64)
        assert np.abs(x).max() > 0.01, k["id"]
        assert clips.silent_fraction(x, a.sample_rate) == 0, k["id"]
        if k["id"].startswith("inst_"):
            assert 3.0 <= len(x)/a.sample_rate <= 10.05, (k["id"], len(x)/a.sample_rate)
    # a clip is a sound you can place in a scene
    st = {"length": 4, "reverb": {"t60": 0.5}, "sources": [{"id": "g", "kind": "inst_guitar", "motion": "Orbit"}]}
    e, length = webui.build_echo(st)
    assert e.render(length).peak_amplitude > 0.1


def test_preset_expansion_matches_the_browser():
    """webui.expand_preset must start from the same values as js/state.js, or a pre-rendered
    preview would sound different from the scene the card opens"""
    import re
    import json
    from pathlib import Path
    from echo import webui
    js = (Path(webui.WEB_DIR) / "js" / "state.js").read_text()

    def const(name):
        body = re.search(rf"export const {name} = (\{{.*?\}});", js, re.S).group(1)
        return json.loads(re.sub(r"(\w+):", r'"\1":', body))

    assert const("BASE") == webui.BASE
    assert const("ROOM0") == webui.ROOM0 and const("REVERB0") == webui.REVERB0 and const("DELAY0") == webui.DELAY0
    st = webui.expand_preset(webui.PRESETS[1])
    first = webui.PRESETS[1]["sources"][0]
    src = st["sources"][0]
    assert src["kind"] == first["kind"] and src["name"] == first["name"]
    assert src["radius"] == first["radius"] and src["doppler"] == 1           # its own value, then the base value


def test_schedule_clips_and_score():
    """clean_clips tidies what the browser sends; Schedule keeps musical and spatial events in one pq.Score
    and says who plays when"""
    from echo import schedule as sc
    import pyquist as pq
    assert sc.clean_clips(None, 10, 3) == [(3, 10, 0.0)]                      # no clips: start to end, as before
    assert sc.clean_clips([], 10, 3) == [] and sc.clean_clips(None, 10, 12) == []
    assert sc.clean_clips([{"start": 5, "end": 20}, {"start": "x", "end": 1}, [1, 2], {"start": 1.5, "end": 3}], 10) \
        == [(1.0, 3.0, 0.0), (5.0, 10, 0.0)]                                  # bad rows dropped, overlap merged, clamped
    assert sc.clean_clips([{"start": 0, "end": 2, "offset": 0}, {"start": 2, "end": 4, "offset": 2}], 10) == [(0.0, 4.0, 0.0)]
    assert len(sc.clean_clips([{"start": 0, "end": 2, "offset": 0}, {"start": 2, "end": 4, "offset": 0}], 10)) == 2
    assert sc.first_start({"start": 9, "clips": [{"start": 4, "end": 6}, {"start": 1, "end": 2}]}) == 1.0
    assert sc.first_start({"start": 9}) == 9.0

    tracks = [dict(id="a", clips=[(0, 6, 0.0)], spatial=sc.spatial_events("Orbit", 12, 0)),
              dict(id="b", clips=[(4, 10, 0.0)], spatial=sc.spatial_events("Flyby", 12, 4, 5)),
              dict(id="c", enabled=False, clips=[(0, 12, 0.0)])]
    sch = sc.Schedule.build(tracks, 12)
    assert isinstance(sch.score, pq.Score)
    times = [e.time for e in sch.score]
    assert times == sorted(times)
    assert {e.kwargs["type"] for e in sch.score} == {"play", "move"}
    assert sch.playing_at(1) == ["a"] and sch.playing_at(5) == ["a", "b"] and sch.playing_at(11) == []   # "c" is off
    tg = sch.together()
    assert tg == [dict(start=4, end=6, tracks=["a", "b"])]
    assert len(sch.plays("c")) == 1 and len(sch.moves("b")) == 1
    j = sch.to_json()
    assert j["together"][0]["tracks"] == ["a", "b"] and any(k["enabled"] is False for _, k in j["events"])


def test_engine_clips_silence_between_and_resume():
    """A sound with clips is silent outside them, and a cut in two halves renders identically to the uncut sound"""
    fs = 44100
    tone = np.sin(2*np.pi*440*np.arange(fs*3)/fs)
    def render(clips, start=0.0):
        e = Echo(fs)
        e.reverb = ReverbSettings(enabled=False)
        e.add_source(tone, "t", motion=Static(0, 3), clips=clips, start=start)
        return e.render(8.0, tail=0.0, normalize=False).samples
    rms = lambda y, a, b: float(np.sqrt(np.mean(y[int(a*fs):int(b*fs)]**2)))
    y = render([(1.0, 3.0, 0.0), (5.0, 7.0, 0.0)])
    assert rms(y, 1.2, 2.8) > 0.01 and rms(y, 5.2, 6.8) > 0.01
    assert rms(y, 0, 0.9) < 1e-6 and rms(y, 3.2, 4.8) < 1e-6 and rms(y, 7.2, 8) < 1e-6
    # old behaviour: no clips = from start to the end
    y0 = render(None, start=2.0)
    assert rms(y0, 0, 1.9) < 1e-6 and rms(y0, 2.2, 7.9) > 0.01
    # a cut (second half has offset = how far in it is) is the same sound as the uncut clip
    whole = render([(1.0, 7.0, 0.0)])
    cut = render([(1.0, 4.0, 0.0), (4.0, 7.0, 3.0)])                       # merged by clean_clips, as the browser sends them
    assert np.allclose(whole[:int(6.9*fs)], cut[:int(6.9*fs)], atol=1e-4)
    # a clip that resumes partway in starts at that point of the sound, not at its beginning
    e = Echo(fs); e.reverb = ReverbSettings(enabled=False)
    ramp = np.linspace(0.0, 1.0, fs*4)
    e.add_source(ramp, "r", motion=Static(0, 3), loop=False, clips=[(0.0, 1.0, 2.0)])
    r = e.render(2.0, tail=0.0, normalize=False).samples
    e2 = Echo(fs); e2.reverb = ReverbSettings(enabled=False)
    e2.add_source(ramp, "r", motion=Static(0, 3), loop=False, clips=[(0.0, 1.0, 0.0)])
    r2 = e2.render(2.0, tail=0.0, normalize=False).samples
    assert np.abs(r).max() > 1.5*np.abs(r2).max()                          # the later part of the ramp is louder


def test_web_enabled_and_scene_schedule():
    """A switched-off sound is not rendered but stays in the scene's schedule, flagged; /api/scene returns the Score"""
    from echo import webui
    st = webui.expand_preset([p for p in webui.PRESETS if p["id"] == "strings"][0])
    st["length"] = 4
    assert all(s["enabled"] is True for s in st["sources"])
    e, _ = webui.build_echo(st)
    assert len(e.sources) == 2
    st["sources"][0]["enabled"] = False
    e, _ = webui.build_echo(st)
    assert len(e.sources) == 1
    st["sources"][1]["clips"] = [{"start": 1, "end": 2, "offset": 0}]
    sc = webui.scene_paths(st)
    ids = {k["track"] for _, k in sc["schedule"]["events"]}
    assert ids == {s["id"] for s in st["sources"]}
    off = [k for _, k in sc["schedule"]["events"] if k["track"] == st["sources"][0]["id"]]
    assert off and all(k["enabled"] is False for k in off)
    assert any(k["type"] == "play" and (k["start"], k["end"]) == (1.0, 2.0) for _, k in sc["schedule"]["events"])
    st["sources"][1]["enabled"] = False
    try:
        webui.render_samples(st, track_change=False)
        assert False
    except ValueError as err:
        assert "switched off" in str(err)
    # a fly-by starts when its sound first comes in
    m = webui.build_motion({"motion": "Flyby", "radius": 5, "clips": [{"start": 6, "end": 9}, {"start": 3, "end": 4}]})
    assert m.start == 3.0


def test_timeline_js_matches_python():
    """js/timeline.js (the browser's arrangement model) is run under node and checked against the server's rules"""
    import json
    import shutil
    import subprocess
    from pathlib import Path
    from echo import webui, schedule as sc
    node = shutil.which("node")
    if node is None:
        print("      (node not installed: skipped)")
        return
    js = (Path(webui.WEB_DIR) / "js" / "timeline.js").resolve()
    prog = f"""
    import * as T from {json.dumps(js.as_uri())};
    const L = 12, out = {{}};
    const s = {{ start: 2, enabled: true }};
    out.implicit = T.clipsOf(s, L);
    out.activeBefore = [T.activeAt(s, 1, L), T.activeAt(s, 2, L), T.activeAt(s, 11.9, L)];
    T.ensureClips(s, L);
    out.cut = T.cutAt(s, 0, 6, L); out.afterCut = JSON.parse(JSON.stringify(s.clips));
    out.cutTooClose = T.cutAt(s, 0, 2.1, L);
    T.moveClip(s, 1, 8, L); out.moved = JSON.parse(JSON.stringify(s.clips));      // clamped to the end of the scene
    T.resizeClip(s, 1, "l", 7, L); out.trimmed = JSON.parse(JSON.stringify(s.clips));
    T.removeClip(s, 0, L); out.start = s.start; out.removed = s.clips.length;
    out.add = T.addClip(s, 0, L); out.added = JSON.parse(JSON.stringify(s.clips));
    const off = {{ start: 0, enabled: false }};
    out.offActive = T.activeAt(off, 3, L);
    const a = {{ start: 0 }}, b = {{ start: 4, clips: [{{ start: 4, end: 9, offset: 0 }}] }}, c = {{ start: 0, enabled: false }};
    out.overlaps = T.overlaps([a, b, c], L);
    console.log(JSON.stringify(out));
    """
    r = subprocess.run([node, "--input-type=module", "-e", prog], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout)
    assert o["implicit"] == [dict(start=2, end=12, offset=0)] and o["activeBefore"] == [False, True, True]
    assert o["cut"] is True and o["cutTooClose"] is False
    assert o["afterCut"] == [dict(start=2, end=6, offset=0), dict(start=6, end=12, offset=4)]
    assert o["moved"][1] == dict(start=8, end=12, offset=4) or o["moved"][1]["end"] == 12            # clamped inside the scene
    assert o["trimmed"][1]["offset"] >= 4                      # trimming the left edge moves where the sound starts from
    assert o["offActive"] is False
    assert o["overlaps"] == [dict(start=4, end=9, idx=[0, 1])]
    # what the browser sends is what the server renders: the cut halves rejoin into one continuous sound
    assert sc.clean_clips(o["afterCut"], 12) == [(2.0, 12.0, 0.0)]
    # the arrangement the browser shows as playing together is the one the server's Score reports
    st = webui.expand_preset([p for p in webui.PRESETS if p["id"] == "strings"][0])
    st["length"] = 12
    st["sources"][0]["clips"] = [dict(start=0, end=5, offset=0)]
    st["sources"][1]["clips"] = [dict(start=3, end=9, offset=0)]
    got = webui.scene_paths(st)["schedule"]["together"]
    assert [(g["start"], g["end"]) for g in got] == [(3.0, 5.0)]


def test_previews_prerender_and_route():
    """Previews render once to disk (16-bit WAV), are cached, cleaned up when stale, don't disturb the
    studio's "difference from last render", and are served with Range support"""
    import tempfile
    import threading
    import urllib.request
    import urllib.error
    import wave
    from pathlib import Path
    from echo import previews, webui

    ents = previews.entries()
    assert "scene_composition" in ents and "sound_inst_bass" in ents
    assert not any(pid.startswith("sound_part_") for pid in ents)               # hidden sounds get no card, no preview
    assert len(ents) == len(webui.PRESETS) + len([k for k in webui.KINDS if not k.get("hidden")])

    before = webui._last_render
    webui.render_samples({"length": 3, "reverb": {"t60": 0.5}, "sources": [{"id": "a", "kind": "ticks"}]}, track_change=False)
    assert webui._last_render is before

    old_dir = previews.PREVIEW_DIR
    with tempfile.TemporaryDirectory() as d:
        previews.PREVIEW_DIR = Path(d)
        try:
            sound = previews.get("sound_inst_bass")
            scene = previews.get("scene_doppler")
            with wave.open(str(sound)) as w:
                assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, f_s)
                assert 3 <= w.getnframes()/f_s <= 10.05
            with wave.open(str(scene)) as w:
                assert (w.getnchannels(), w.getsampwidth()) == (2, 2) and w.getnframes()/f_s >= 8
            stamp = sound.stat().st_mtime_ns
            assert previews.get("sound_inst_bass") == sound and sound.stat().st_mtime_ns == stamp   # cached, not rendered again
            assert previews.get("nope") is None
            info = previews.catalog_info()
            assert info["sounds"]["inst_bass"]["seconds"] > 3 and "seconds" not in info["sounds"]["inst_lead"]
            assert info["scenes"]["doppler"]["url"].startswith("/api/preview/scene_doppler?v=")

            (Path(d) / "sound_inst_bass-0000000000.wav").write_bytes(b"old")      # an out-of-date preview
            previews._clean(previews.entries())
            assert sound.is_file() and not (Path(d) / "sound_inst_bass-0000000000.wav").exists()

            server = webui._make_server(8790)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{server.server_address[1]}"
            try:
                with urllib.request.urlopen(base + info["sounds"]["inst_bass"]["url"]) as r:
                    body = r.read()
                    assert r.status == 200 and r.headers["Content-Type"] == "audio/wav" and "immutable" in r.headers["Cache-Control"]
                assert body == sound.read_bytes()
                req = urllib.request.Request(base + "/api/preview/sound_inst_bass", headers={"Range": "bytes=10-19"})
                with urllib.request.urlopen(req) as r:
                    assert r.status == 206 and r.read() == body[10:20]
                    assert r.headers["Content-Range"] == f"bytes 10-19/{len(body)}"
                req = urllib.request.Request(base + "/api/preview/sound_inst_bass", headers={"Range": "bytes=-4"})
                with urllib.request.urlopen(req) as r:
                    assert r.read() == body[-4:]
                for bad in ("/api/preview/nope", "/api/preview/..%2Fapp", "/api/preview/"):
                    try:
                        urllib.request.urlopen(base + bad)
                        assert False, bad
                    except urllib.error.HTTPError as err:
                        assert err.code == 404, (bad, err.code)
                import json as _json
                with urllib.request.urlopen(base + "/api/catalog") as r:
                    cat = _json.loads(r.read())
                assert next(k for k in cat["kinds"] if k["id"] == "inst_bass")["preview"]["url"] == info["sounds"]["inst_bass"]["url"]
                assert all("preview" in p for p in cat["presets"])
                assert all("preview" not in k for k in cat["kinds"] if k.get("hidden"))
            finally:
                server.shutdown()
                server.server_close()
        finally:
            previews.PREVIEW_DIR = old_dir


def test_mastering():
    from echo import mastering
    import pyquist as pq
    y = (0.9*np.sin(2*np.pi*440*np.arange(f_s*4)/f_s))[:, None].repeat(2, axis=1)
    out = mastering.master(pq.Audio(y.astype(np.float32), f_s), fade_out=1.0)
    assert abs(out.peak_amplitude - 10**(-1/20)) < 0.02
    assert np.max(np.abs(out.samples[-10:])) < 0.01 and np.max(np.abs(out.samples[:5])) < 0.01


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in tests:
        fn()
        print("ok  ", fn.__name__)
    print(f"\nall {len(tests)} tests passed")