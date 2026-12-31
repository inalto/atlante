//! Adaptive layout (ux.md §2): size classes from the window size in points
//! and the rectangles of every shell region.
//!
//! | class | regions |
//! |---|---|
//! | Compact (< 600 wide) | bottom bar 64 + 3-detent sheet over the 3D view, FABs on the right in the lower two thirds |
//! | PhoneLandscape (height < 480) | 56 rail + 320 floating side sheet |
//! | Medium (600–839) | 80 rail + viewport + 360 collapsible side panel |
//! | Expanded (≥ 840) | 80 rail + 280 left pane (secondary screens) + viewport + 380 detail pane (only while something is selected) |

use crate::state::{Screen, SheetDetent};
use egui::{pos2, Rect};

/// Window size class.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SizeClass {
    Compact,
    PhoneLandscape,
    Medium,
    Expanded,
}

impl SizeClass {
    /// From the usable size in points.
    pub fn from_size(width: f32, height: f32) -> SizeClass {
        if height < 480.0 && width > height {
            SizeClass::PhoneLandscape
        } else if width < 600.0 {
            SizeClass::Compact
        } else if width < 840.0 {
            SizeClass::Medium
        } else {
            SizeClass::Expanded
        }
    }

    /// Bottom navigation bar instead of a rail.
    pub fn has_bottom_bar(self) -> bool {
        self == SizeClass::Compact
    }

    pub fn rail_width(self) -> f32 {
        match self {
            SizeClass::Compact => 0.0,
            SizeClass::PhoneLandscape => 56.0,
            SizeClass::Medium | SizeClass::Expanded => 80.0,
        }
    }

    /// Compact layouts put the actions on floating buttons over the 3D view
    /// instead of a toolbar.
    pub fn uses_fabs(self) -> bool {
        matches!(self, SizeClass::Compact | SizeClass::PhoneLandscape)
    }
}

/// Fixed dimensions (points).
pub mod dim {
    pub const BOTTOM_BAR: f32 = 64.0;
    pub const SHEET_PEEK: f32 = 96.0;
    pub const SHEET_HALF: f32 = 0.45;
    pub const SHEET_FULL: f32 = 0.92;
    pub const SIDE_SHEET: f32 = 320.0;
    pub const SIDE_PANEL: f32 = 360.0;
    pub const LEFT_PANE: f32 = 280.0;
    pub const DETAIL_PANE: f32 = 380.0;
    /// Margin of floating surfaces from the edges.
    pub const FLOAT_MARGIN: f32 = 12.0;
    /// Floating action button side (compact / phone landscape).
    pub const FAB: f32 = 48.0;
    /// Viewport toolbar height (medium / expanded).
    pub const TOOLBAR: f32 = 48.0;
}

/// Heights of the three sheet detents for a body of height `body` (the
/// space above the bottom bar).
pub fn sheet_heights(body: f32) -> [f32; 3] {
    let peek = dim::SHEET_PEEK.min(body);
    let half = (body * dim::SHEET_HALF).max(peek);
    let full = (body * dim::SHEET_FULL).max(half);
    [peek, half, full]
}

pub fn detent_height(d: SheetDetent, body: f32) -> f32 {
    let h = sheet_heights(body);
    match d {
        SheetDetent::Peek => h[0],
        SheetDetent::Half => h[1],
        SheetDetent::Full => h[2],
    }
}

/// Detent to snap to after a drag released at `height` with vertical
/// `velocity` (points/s, positive = finger moving down = sheet shrinking).
/// A fling (> 600 pt/s) moves one detent in its direction; otherwise the
/// nearest detent wins.
pub fn snap_detent(height: f32, velocity: f32, body: f32) -> SheetDetent {
    let hs = sheet_heights(body);
    let nearest = (0..3)
        .min_by(|&a, &b| (hs[a] - height).abs().total_cmp(&(hs[b] - height).abs()))
        .unwrap_or(0);
    const FLING: f32 = 600.0;
    let idx = if velocity.abs() > FLING {
        if velocity < 0.0 {
            // Growing: first detent above the current height.
            (0..3).find(|&i| hs[i] > height + 1.0).unwrap_or(2)
        } else {
            (0..3).rev().find(|&i| hs[i] < height - 1.0).unwrap_or(0)
        }
    } else {
        nearest
    };
    SheetDetent::ALL[idx]
}

/// Input of [`compute`].
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct LayoutInput {
    /// Whole window in points.
    pub screen: Rect,
    /// Window minus the safe-area insets.
    pub safe: Rect,
    pub current: Screen,
    /// Current (animated) sheet height in points (compact only).
    pub sheet_height: f32,
    /// Medium: side panel open.
    pub panel_open: bool,
    /// Expanded: something to show in the detail pane (a selection or a
    /// movement). With nothing selected the pane collapses and the 3D view
    /// takes the whole width.
    pub detail_open: bool,
    pub left_handed: bool,
}

/// Where everything goes, in points.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ShellLayout {
    pub class: SizeClass,
    pub rail: Option<Rect>,
    pub bottom_bar: Option<Rect>,
    /// Expanded: left pane hosting the current secondary screen.
    pub left_pane: Option<Rect>,
    /// Docked right pane (medium side panel / expanded detail pane).
    pub right_pane: Option<Rect>,
    /// Compact: the sheet rectangle at its current height.
    pub sheet: Option<Rect>,
    /// Phone landscape: floating side sheet.
    pub side_sheet: Option<Rect>,
    /// Body height the sheet detents are computed from (compact).
    pub sheet_body: f32,
    /// Area drawn by the 3D renderer.
    pub viewport: Rect,
    /// Part of `viewport` not covered by floating UI (framing target).
    pub free: Rect,
    /// Floating controls go on the left edge (left-handed mode).
    pub controls_left: bool,
}

impl ShellLayout {
    /// Insets (points) of `free` inside `viewport`.
    pub fn covered(&self) -> [f32; 4] {
        [
            (self.free.left() - self.viewport.left()).max(0.0),
            (self.viewport.right() - self.free.right()).max(0.0),
            (self.free.top() - self.viewport.top()).max(0.0),
            (self.viewport.bottom() - self.free.bottom()).max(0.0),
        ]
    }
}

/// Computes the shell layout.
pub fn compute(inp: &LayoutInput) -> ShellLayout {
    let safe = inp.safe;
    let screen = inp.screen;
    let class = SizeClass::from_size(safe.width(), safe.height());
    let m = dim::FLOAT_MARGIN;
    let mut out = ShellLayout {
        class,
        rail: None,
        bottom_bar: None,
        left_pane: None,
        right_pane: None,
        sheet: None,
        side_sheet: None,
        sheet_body: 0.0,
        viewport: screen,
        free: safe,
        controls_left: inp.left_handed,
    };
    match class {
        SizeClass::Compact => {
            let bar_top = safe.bottom() - dim::BOTTOM_BAR;
            out.bottom_bar = Some(Rect::from_min_max(
                pos2(screen.left(), bar_top),
                pos2(screen.right(), screen.bottom()),
            ));
            let body = (bar_top - safe.top()).max(0.0);
            out.sheet_body = body;
            let h = inp.sheet_height.clamp(0.0, body);
            let sheet =
                Rect::from_min_max(pos2(safe.left(), bar_top - h), pos2(safe.right(), bar_top));
            out.sheet = Some(sheet);
            // The 3D view extends under the status bar and the sheet.
            out.viewport = Rect::from_min_max(screen.min, pos2(screen.right(), bar_top));
            out.free = Rect::from_min_max(
                pos2(safe.left(), safe.top() + 56.0),
                pos2(safe.right(), sheet.top()),
            );
        }
        SizeClass::PhoneLandscape => {
            let rail = Rect::from_min_max(
                pos2(screen.left(), screen.top()),
                pos2(safe.left() + class.rail_width(), screen.bottom()),
            );
            out.rail = Some(rail);
            out.viewport = Rect::from_min_max(pos2(rail.right(), screen.top()), screen.max);
            let side = Rect::from_min_max(
                pos2(safe.right() - dim::SIDE_SHEET - m, safe.top() + m),
                pos2(safe.right() - m, safe.bottom() - m),
            );
            out.side_sheet = Some(side);
            out.free = Rect::from_min_max(
                pos2(rail.right(), safe.top()),
                pos2(side.left() - m, safe.bottom()),
            );
        }
        SizeClass::Medium | SizeClass::Expanded => {
            let rail = Rect::from_min_max(
                pos2(screen.left(), screen.top()),
                pos2(safe.left() + class.rail_width(), screen.bottom()),
            );
            out.rail = Some(rail);
            let mut left = rail.right();
            let mut right = screen.right();
            if class == SizeClass::Expanded {
                if inp.current != Screen::Explore {
                    let lp = Rect::from_min_max(
                        pos2(left, screen.top()),
                        pos2(left + dim::LEFT_PANE, screen.bottom()),
                    );
                    out.left_pane = Some(lp);
                    left = lp.right();
                }
                if inp.detail_open {
                    let rp = Rect::from_min_max(
                        pos2(safe.right() - dim::DETAIL_PANE, screen.top()),
                        screen.max,
                    );
                    out.right_pane = Some(rp);
                    right = rp.left();
                }
            } else if inp.panel_open {
                let rp = Rect::from_min_max(
                    pos2(safe.right() - dim::SIDE_PANEL, screen.top()),
                    screen.max,
                );
                out.right_pane = Some(rp);
                right = rp.left();
            }
            out.viewport =
                Rect::from_min_max(pos2(left, screen.top()), pos2(right, screen.bottom()));
            out.free = Rect::from_min_max(
                pos2(left, safe.top() + dim::TOOLBAR + m),
                pos2(right, safe.bottom() - 56.0),
            );
        }
    }
    // Keep the free area inside the viewport and non-degenerate.
    let f = out.free.intersect(out.viewport);
    out.free = if f.width() >= 40.0 && f.height() >= 40.0 {
        f
    } else {
        out.viewport
    };
    out
}

/// Rectangles of `n` floating buttons of size `size` stacked on the right
/// (or left) edge of `area`, in the lower two thirds, bottom-aligned above
/// `bottom_limit`. Buttons that do not fit are dropped from the end of the
/// priority order (index 0 = most important = closest to the thumb).
/// Area the toast is centred in, at its bottom edge: the free viewport
/// above `bottom_gap`, minus the floating button column on phones (so a
/// long message never covers "Strati" or the other buttons).
pub fn toast_area(lay: &ShellLayout, bottom_gap: f32) -> Rect {
    let mut a = Rect::from_min_max(
        lay.free.min,
        pos2(lay.free.right(), lay.free.bottom() - bottom_gap),
    );
    if lay.class.uses_fabs() {
        let clear = dim::FLOAT_MARGIN + dim::FAB + dim::FLOAT_MARGIN;
        if lay.controls_left {
            a.min.x = (lay.free.left() + clear).min(a.max.x);
        } else {
            a.max.x = (lay.free.right() - clear).max(a.min.x);
        }
    }
    a
}

pub fn fab_column(
    area: Rect,
    bottom_limit: f32,
    n: usize,
    size: f32,
    gap: f32,
    left: bool,
) -> Vec<Rect> {
    let m = dim::FLOAT_MARGIN;
    // Keep clear of the selection chip that floats under the status bar.
    let top_limit = area.top() + 72.0;
    let bottom = bottom_limit.min(area.bottom()) - m;
    let room = (bottom - top_limit).max(0.0);
    let fit = (((room + gap) / (size + gap)).floor() as usize).min(n);
    let x = if left {
        area.left() + m
    } else {
        area.right() - m - size
    };
    (0..fit)
        .map(|i| {
            let y = bottom - size - i as f32 * (size + gap);
            Rect::from_min_size(pos2(x, y), egui::vec2(size, size))
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn r(w: f32, h: f32) -> Rect {
        Rect::from_min_size(pos2(0.0, 0.0), egui::vec2(w, h))
    }

    #[test]
    fn size_classes() {
        assert_eq!(SizeClass::from_size(390.0, 844.0), SizeClass::Compact);
        assert_eq!(
            SizeClass::from_size(844.0, 390.0),
            SizeClass::PhoneLandscape
        );
        assert_eq!(SizeClass::from_size(599.0, 900.0), SizeClass::Compact);
        assert_eq!(SizeClass::from_size(600.0, 900.0), SizeClass::Medium);
        assert_eq!(SizeClass::from_size(820.0, 1180.0), SizeClass::Medium);
        assert_eq!(SizeClass::from_size(840.0, 600.0), SizeClass::Expanded);
        assert_eq!(SizeClass::from_size(1440.0, 900.0), SizeClass::Expanded);
        // Small square window: not landscape.
        assert_eq!(SizeClass::from_size(400.0, 420.0), SizeClass::Compact);
    }

    #[test]
    fn detents_and_snapping() {
        let body = 700.0;
        let [p, h, f] = sheet_heights(body);
        assert_eq!(p, 96.0);
        assert!((h - 315.0).abs() < 0.01);
        assert!((f - 644.0).abs() < 0.01);
        assert_eq!(snap_detent(120.0, 0.0, body), SheetDetent::Peek);
        assert_eq!(snap_detent(290.0, 0.0, body), SheetDetent::Half);
        assert_eq!(snap_detent(600.0, 0.0, body), SheetDetent::Full);
        // Flings move one detent in their direction.
        assert_eq!(snap_detent(120.0, -900.0, body), SheetDetent::Half);
        assert_eq!(snap_detent(330.0, -900.0, body), SheetDetent::Full);
        assert_eq!(snap_detent(300.0, 900.0, body), SheetDetent::Peek);
        assert_eq!(snap_detent(640.0, 900.0, body), SheetDetent::Half);
        // Tiny body: detents never exceed it and stay ordered.
        let [p, h, f] = sheet_heights(60.0);
        assert!(p <= 60.0 && p <= h && h <= f);
        assert_eq!(SheetDetent::Full.next(), SheetDetent::Peek);
    }

    fn input(w: f32, h: f32, screen: Screen) -> LayoutInput {
        LayoutInput {
            screen: r(w, h),
            safe: r(w, h),
            current: screen,
            sheet_height: 96.0,
            panel_open: true,
            detail_open: true,
            left_handed: false,
        }
    }

    #[test]
    fn toast_keeps_clear_of_the_floating_buttons() {
        for left_handed in [false, true] {
            let mut inp = input(390.0, 844.0, Screen::Explore);
            inp.left_handed = left_handed;
            let l = compute(&inp);
            let area = toast_area(&l, 12.0);
            let fabs = fab_column(l.free, l.free.bottom(), 6, dim::FAB, 8.0, l.controls_left);
            assert!(!fabs.is_empty());
            for f in fabs {
                assert!(
                    f.left() >= area.right() || f.right() <= area.left(),
                    "left_handed={left_handed}: {f:?} vs {area:?}"
                );
            }
        }
        // Tablet / desktop: no floating column, the whole free width.
        let l = compute(&input(1440.0, 900.0, Screen::Explore));
        assert_eq!(toast_area(&l, 0.0).width(), l.free.width());
    }

    #[test]
    fn compact_layout() {
        let l = compute(&input(390.0, 844.0, Screen::Explore));
        assert_eq!(l.class, SizeClass::Compact);
        let bar = l.bottom_bar.unwrap();
        assert_eq!(bar.height(), dim::BOTTOM_BAR);
        let sheet = l.sheet.unwrap();
        assert_eq!(sheet.bottom(), bar.top());
        assert_eq!(sheet.height(), 96.0);
        assert_eq!(l.viewport.bottom(), bar.top());
        assert!(l.free.bottom() <= sheet.top());
        assert!(l.rail.is_none());
    }

    #[test]
    fn safe_area_is_respected() {
        let mut i = input(390.0, 844.0, Screen::Explore);
        i.safe = Rect::from_min_max(pos2(0.0, 47.0), pos2(390.0, 810.0));
        let l = compute(&i);
        assert_eq!(l.bottom_bar.unwrap().top(), 810.0 - dim::BOTTOM_BAR);
        assert_eq!(
            l.bottom_bar.unwrap().bottom(),
            844.0,
            "bar background fills the home indicator"
        );
        assert!(l.free.top() >= 47.0);
    }

    #[test]
    fn medium_and_expanded_layouts() {
        let l = compute(&input(820.0, 1180.0, Screen::Explore));
        assert_eq!(l.class, SizeClass::Medium);
        assert_eq!(l.rail.unwrap().width(), 80.0);
        assert_eq!(l.right_pane.unwrap().width(), dim::SIDE_PANEL);
        assert_eq!(l.viewport.left(), 80.0);
        assert_eq!(l.viewport.right(), 820.0 - dim::SIDE_PANEL);
        let mut i = input(820.0, 1180.0, Screen::Explore);
        i.panel_open = false;
        assert_eq!(compute(&i).viewport.right(), 820.0);

        let l = compute(&input(1440.0, 900.0, Screen::Explore));
        assert_eq!(l.class, SizeClass::Expanded);
        assert!(l.left_pane.is_none());
        assert_eq!(l.right_pane.unwrap().width(), dim::DETAIL_PANE);
        let l = compute(&input(1440.0, 900.0, Screen::Browse));
        assert_eq!(l.left_pane.unwrap().width(), dim::LEFT_PANE);
        assert_eq!(l.viewport.left(), 80.0 + dim::LEFT_PANE);
    }

    #[test]
    fn expanded_detail_pane_collapses_when_nothing_is_selected() {
        let mut i = input(1440.0, 900.0, Screen::Explore);
        i.detail_open = false;
        let l = compute(&i);
        assert!(l.right_pane.is_none());
        assert_eq!(l.viewport.right(), 1440.0, "3D view takes the freed 380 pt");
        assert_eq!(l.viewport.left(), 80.0);
        assert!(l.free.right() <= l.viewport.right() && l.free.width() > 1200.0);
        // The secondary screen keeps its left pane.
        i.current = Screen::Browse;
        let l = compute(&i);
        assert!(l.left_pane.is_some() && l.right_pane.is_none());
        // Medium is driven by `panel_open`, not by `detail_open`.
        let mut m = input(820.0, 1180.0, Screen::Explore);
        m.detail_open = false;
        assert!(compute(&m).right_pane.is_some());
    }

    #[test]
    fn landscape_layout() {
        let l = compute(&input(844.0, 390.0, Screen::Explore));
        assert_eq!(l.class, SizeClass::PhoneLandscape);
        assert_eq!(l.rail.unwrap().width(), 56.0);
        assert_eq!(l.side_sheet.unwrap().width(), dim::SIDE_SHEET);
        assert!(l.free.right() <= l.side_sheet.unwrap().left());
    }

    #[test]
    fn fab_column_fits_and_mirrors() {
        let area = r(390.0, 780.0);
        let v = fab_column(area, 684.0, 6, 48.0, 8.0, false);
        assert_eq!(v.len(), 6);
        assert!(v.iter().all(|b| b.top() >= 72.0 && b.bottom() <= 684.0));
        assert!(v[0].bottom() > v[1].bottom(), "first = lowest");
        assert!(v[0].right() <= 390.0 && v[0].left() > 300.0);
        let few = fab_column(area, 260.0, 6, 48.0, 8.0, true);
        assert!(few.len() < 6);
        assert!(few.iter().all(|b| b.left() < 100.0));
        assert!(fab_column(area, 100.0, 6, 48.0, 8.0, false).is_empty());
    }
}
