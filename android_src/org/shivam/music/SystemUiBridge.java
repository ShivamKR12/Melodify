package org.shivam.music;

import android.app.Activity;
import android.graphics.Color;
import android.graphics.Insets;
import android.graphics.drawable.ColorDrawable;
import android.os.Build;
import android.util.Log;
import android.view.SurfaceView;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;

import java.lang.ref.WeakReference;

/**
 * Edge-to-edge system bar helper for the Melodify activity.
 *
 * The Kivy root layout paints the app background itself, so the status and
 * navigation bars are made transparent and the Kivy root is padded by the
 * reported insets (via {@link #getSystemBarInsetsPx}). This keeps every control
 * below the status bar while the background colour flows behind both bars.
 *
 * All work is marshalled to the Android UI thread; every SDK branch is guarded
 * because the bridge is compiled against the platform SDK without AndroidX.
 *
 * OI-064: the applied policy is cached and re-imposed whenever window insets
 * are re-dispatched (sticky listener) or on demand ({@link #reapplyLastPolicy}).
 * Samsung One UI resets APPEARANCE_LIGHT_STATUS_BARS when the Samsung IME
 * attaches/detaches, which used to flip the status-bar icons to the wrong
 * polarity over the light Search header.
 */
public final class SystemUiBridge {

    private static final String TAG = "SystemUiBridge";

    private static int _lastStatusArgb = 0xFF121212;
    private static int _lastNavArgb = 0xFF121212;
    private static boolean _lastLightStatus = false;
    private static boolean _lastLightNav = false;
    private static boolean _lastTransparent = false;
    private static boolean _reapplying = false;
    private static WeakReference<View> _stickyViewRef = null;

    private SystemUiBridge() {}

    private static int dimensPx(Activity activity, String name) {
        try {
            int id = activity.getResources().getIdentifier(name, "dimen", "android");
            if (id > 0) {
                return activity.getResources().getDimensionPixelSize(id);
            }
        } catch (Throwable ignored) {
        }
        return 0;
    }

    private static SurfaceView findSurfaceView(View root) {
        if (root instanceof SurfaceView) {
            return (SurfaceView) root;
        }
        if (root instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) root;
            for (int i = 0; i < group.getChildCount(); i++) {
                SurfaceView found = findSurfaceView(group.getChildAt(i));
                if (found != null) {
                    return found;
                }
            }
        }
        return null;
    }

    /**
     * Draw the app behind transparent status/navigation bars.
     *
     * @param backgroundArgb opaque app-background colour (0xAARRGGBB)
     * @param lightIcons     true for a light theme (dark system-bar glyphs)
     */
    public static void applyEdgeToEdge(final Activity activity, final int backgroundArgb, final boolean lightIcons) {
        applyInternal(activity, backgroundArgb, backgroundArgb, lightIcons, lightIcons, true);
    }

    /**
     * Give the status bar and the navigation bar independent colours and icon
     * polarity (OI-061).
     *
     * The Kivy root layout has a single background, so it can never show Home's
     * bluish header tint under the clock while the bottom nav keeps its own
     * surface colour. Painting each bar with its own opaque colour solves that
     * without touching the Kivy layout.
     *
     * Only meaningful while {@code targetSdk <= 34}: Android 15+ (SDK 35)
     * enforces edge-to-edge and ignores explicit bar colours. The 3-arg
     * overload above stays as the fallback for that case and for old APKs.
     *
     * @param statusArgb  opaque status-bar colour (0xAARRGGBB)
     * @param navArgb     opaque navigation-bar colour (0xAARRGGBB)
     * @param lightStatus true for dark status-bar glyphs (light background)
     * @param lightNav    true for dark navigation-bar glyphs (light background)
     */
    public static void applyEdgeToEdgeSplit(final Activity activity, final int statusArgb, final int navArgb,
                                            final boolean lightStatus, final boolean lightNav) {
        applyInternal(activity, statusArgb, navArgb, lightStatus, lightNav, false);
    }

    private static void applyInternal(final Activity activity, final int statusArgb, final int navArgb,
                                      final boolean lightStatus, final boolean lightNav,
                                      final boolean transparentBars) {
        if (activity == null) {
            return;
        }
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                try {
                    Window window = activity.getWindow();
                    if (window == null) {
                        return;
                    }
                    _lastStatusArgb = statusArgb;
                    _lastNavArgb = navArgb;
                    _lastLightStatus = lightStatus;
                    _lastLightNav = lightNav;
                    _lastTransparent = transparentBars;
                    applyNow(window, statusArgb, navArgb, lightStatus, lightNav, transparentBars);
                    installStickyListener(activity, window);
                } catch (Throwable t) {
                    Log.w(TAG, "applyEdgeToEdge failed", t);
                }
            }
        });
    }

    private static void applyNow(Window window, int statusArgb, int navArgb,
                                 boolean lightStatus, boolean lightNav, boolean transparentBars) {
        window.clearFlags(
                WindowManager.LayoutParams.FLAG_TRANSLUCENT_STATUS
                        | WindowManager.LayoutParams.FLAG_TRANSLUCENT_NAVIGATION);
        window.addFlags(WindowManager.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS);
        if (Build.VERSION.SDK_INT >= 28) {
            WindowManager.LayoutParams lp = window.getAttributes();
            int desiredCutout = (Build.VERSION.SDK_INT >= 30)
                    ? WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS
                    : WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            int desiredSoftInput = WindowManager.LayoutParams.SOFT_INPUT_ADJUST_NOTHING
                    | WindowManager.LayoutParams.SOFT_INPUT_STATE_UNCHANGED;
            boolean changed = false;
            if (lp.layoutInDisplayCutoutMode != desiredCutout) {
                lp.layoutInDisplayCutoutMode = desiredCutout;
                changed = true;
            }
            if ((lp.softInputMode & WindowManager.LayoutParams.SOFT_INPUT_MASK_ADJUST)
                    != WindowManager.LayoutParams.SOFT_INPUT_ADJUST_NOTHING) {
                lp.softInputMode = (lp.softInputMode & ~WindowManager.LayoutParams.SOFT_INPUT_MASK_ADJUST)
                        | desiredSoftInput;
                changed = true;
            }
            if (changed) {
                window.setAttributes(lp);
            }
        } else {
            window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_NOTHING);
        }
        window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
        if (Build.VERSION.SDK_INT >= 30) {
            window.setDecorFitsSystemWindows(false);
            window.setStatusBarColor(Color.TRANSPARENT);
            window.setNavigationBarColor(Color.TRANSPARENT);
            if (Build.VERSION.SDK_INT >= 29) {
                window.setStatusBarContrastEnforced(false);
                window.setNavigationBarContrastEnforced(false);
            }
            WindowInsetsController controller = window.getInsetsController();
            if (controller != null) {
                int mask = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                        | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
                int appearance = (lightStatus ? WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS : 0)
                        | (lightNav ? WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS : 0);
                controller.setSystemBarsAppearance(appearance, mask);
            }
        } else {
            int flags = View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                    | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION;
            if (lightStatus && Build.VERSION.SDK_INT >= 23) {
                flags |= View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR;
            }
            if (lightNav && Build.VERSION.SDK_INT >= 26) {
                flags |= View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
            }
            window.getDecorView().setSystemUiVisibility(flags);
            window.setStatusBarColor(Color.TRANSPARENT);
            window.setNavigationBarColor(Color.TRANSPARENT);
        }
        View decor = window.getDecorView();
        if (decor != null) {
            decor.setBackground(new ColorDrawable(Color.TRANSPARENT));
            decor.invalidate();
        }
    }

    /**
     * Install a sticky OnApplyWindowInsetsListener on the decor view so the
     * last applied bar colours and icon polarity are re-imposed whenever
     * insets are re-dispatched (IME show/hide, split-screen, rotation).
     * Delegates to {@code v.onApplyWindowInsets(insets)} so child views
     * (SDLSurface, DummyEdit) still receive full insets cleanly.
     */
    private static void installStickyListener(final Activity activity, Window window) {
        try {
            View decor = window.getDecorView();
            if (decor == null) {
                return;
            }
            View bound = (_stickyViewRef != null) ? _stickyViewRef.get() : null;
            if (bound == decor) {
                return;
            }
            _stickyViewRef = new WeakReference<View>(decor);
            decor.setOnApplyWindowInsetsListener(new View.OnApplyWindowInsetsListener() {
                @Override
                public WindowInsets onApplyWindowInsets(View v, WindowInsets insets) {
                    if (!_reapplying && activity.getWindow() != null) {
                        reapplyAppearanceOnly(activity.getWindow());
                    }
                    return v.onApplyWindowInsets(insets);
                }
            });
            decor.requestApplyInsets();
        } catch (Throwable t) {
            Log.w(TAG, "installStickyListener failed", t);
        }
    }

    private static void applyAppearanceOnly(Window window, int statusArgb, int navArgb,
                                            boolean lightStatus, boolean lightNav, boolean transparentBars) {
        window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
        if (Build.VERSION.SDK_INT >= 30) {
            window.setStatusBarColor(Color.TRANSPARENT);
            window.setNavigationBarColor(Color.TRANSPARENT);
            WindowInsetsController controller = window.getInsetsController();
            if (controller != null) {
                int mask = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                        | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
                int appearance = (lightStatus ? WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS : 0)
                        | (lightNav ? WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS : 0);
                controller.setSystemBarsAppearance(appearance, mask);
            }
        } else {
            int flags = View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                    | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION;
            if (lightStatus && Build.VERSION.SDK_INT >= 23) {
                flags |= View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR;
            }
            if (lightNav && Build.VERSION.SDK_INT >= 26) {
                flags |= View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
            }
            View decor = window.getDecorView();
            if (decor != null) {
                decor.setSystemUiVisibility(flags);
            }
            window.setStatusBarColor(Color.TRANSPARENT);
            window.setNavigationBarColor(Color.TRANSPARENT);
        }
        View decor = window.getDecorView();
        if (decor != null) {
            decor.setBackground(new ColorDrawable(Color.TRANSPARENT));
            decor.invalidate();
        }
    }

    private static void reapplyAppearanceOnly(Window window) {
        if (_reapplying) {
            return;
        }
        _reapplying = true;
        try {
            applyAppearanceOnly(window, _lastStatusArgb, _lastNavArgb, _lastLightStatus, _lastLightNav, _lastTransparent);
        } catch (Throwable t) {
            Log.w(TAG, "reapplyAppearanceOnly failed", t);
        } finally {
            _reapplying = false;
        }
    }

    private static void reapplyLastPolicyInternal(Window window) {
        if (_reapplying) {
            return;
        }
        _reapplying = true;
        try {
            applyNow(window, _lastStatusArgb, _lastNavArgb, _lastLightStatus, _lastLightNav, _lastTransparent);
        } catch (Throwable t) {
            Log.w(TAG, "reapplyLastPolicy failed", t);
        } finally {
            _reapplying = false;
        }
    }

    /**
     * Re-apply the cached bar policy on demand. Called from Python when the
     * search field gains focus (IME opens) so dark glyphs survive the Samsung
     * IME resetting the system appearance over the light header (OI-064).
     */
    public static void reapplyLastPolicy(final Activity activity) {
        if (activity == null) {
            return;
        }
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                try {
                    Window window = activity.getWindow();
                    if (window == null) {
                        return;
                    }
                    reapplyLastPolicyInternal(window);
                    installStickyListener(activity, window);
                } catch (Throwable t) {
                    Log.w(TAG, "reapplyLastPolicy failed", t);
                }
            }
        });
    }

    /** @return {top, bottom, left, right, ime} insets in physical pixels. */
    public static int[] getSystemBarInsetsPx(final Activity activity) {
        final int[] out = new int[] {0, 0, 0, 0, 0};
        if (activity == null) {
            return out;
        }
        try {
            View decor = activity.getWindow().getDecorView();
            WindowInsets insets = (decor != null) ? decor.getRootWindowInsets() : null;
            if (insets != null) {
                if (Build.VERSION.SDK_INT >= 30) {
                    // System bars (status + navigation): top, bottom, left, right.
                    Insets bars = insets.getInsets(
                            WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                    out[0] = bars.top;
                    out[1] = bars.bottom;
                    out[2] = bars.left;
                    out[3] = bars.right;
                    // IME (keyboard) inset - bottom is the meaningful component.
                    Insets imeInsets = insets.getInsets(WindowInsets.Type.ime());
                    out[4] = imeInsets.bottom;
                } else {
                    out[0] = insets.getSystemWindowInsetTop();
                    out[1] = insets.getSystemWindowInsetBottom();
                }
            }
            if (out[0] <= 0) {
                out[0] = dimensPx(activity, "status_bar_height");
            }
            if (out[1] <= 0) {
                out[1] = dimensPx(activity, "navigation_bar_height");
            }
            // Subtract space already occupied by the SurfaceView/content so we
            // don't double-pad when Kivy has already consumed part of the inset.
            View target = findSurfaceView(decor);
            if (target == null) {
                target = activity.findViewById(android.R.id.content);
            }
            if (decor != null && target != null && decor.getHeight() > 0 && target.getHeight() > 0) {
                int[] targetLoc = new int[2];
                int[] decorLoc = new int[2];
                target.getLocationOnScreen(targetLoc);
                decor.getLocationOnScreen(decorLoc);
                int alreadyTop = Math.max(0, targetLoc[1] - decorLoc[1]);
                int decorBottom = decorLoc[1] + decor.getHeight();
                int targetBottom = targetLoc[1] + target.getHeight();
                int alreadyBottom = Math.max(0, decorBottom - targetBottom);
                out[0] = Math.max(0, out[0] - alreadyTop);
                out[1] = Math.max(0, out[1] - alreadyBottom);
            }
        } catch (Throwable t) {
            Log.w(TAG, "getSystemBarInsetsPx failed", t);
        }
        return out;
    }
}
