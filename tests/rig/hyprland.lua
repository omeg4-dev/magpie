-- Config of the NESTED test Hyprland (see up.sh). Never loaded by the real session.
hl.monitor({ output = "WAYLAND-1", mode = "640x360@60", position = "6000x0", scale = 1 })
hl.monitor({ output = "R1", mode = "2560x1440@180", position = "0x0", scale = 1.25 })
hl.monitor({ output = "R2", mode = "1920x1080@240", position = "2048x0", scale = 1 })       -- only with RIG_SECOND=1

hl.config({
    input = { kb_layout = "de" },
    general = { gaps_in = 5, gaps_out = 10, border_size = 1 },
    decoration = { blur = { enabled = true, size = 6, passes = 3 } },
    misc = { disable_hyprland_logo = true, disable_splash_rendering = true, force_default_wallpaper = 0,
             background_color = "0xff00ff", disable_autoreload = true },
    ecosystem = { no_update_news = true, no_donation_nag = true },
})

-- The same rules the tool runs with for real.
hl.layer_rule({ no_anim = true, blur = true, ignore_alpha = 0.05, match = { namespace = "magpie" } })
hl.layer_rule({ no_anim = true, blur = true, ignore_alpha = 0.05, match = { namespace = "magpie-shot" } })
-- The clipboard window in Qt. Its soft shadow is part of the surface and must not be blurred, hence the higher limit.
hl.layer_rule({ no_anim = true, blur = true, ignore_alpha = 0.6, match = { namespace = "magpie-window" } })
-- The screenshot tool in Qt: moves by itself, and blurs nothing.
hl.layer_rule({ no_anim = true, match = { namespace = "magpie-snap(-preview)?" } })
