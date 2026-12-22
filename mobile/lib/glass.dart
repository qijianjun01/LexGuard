import 'dart:ui';

import 'package:flutter/material.dart';

/// A full-width liquid-glass action button used by the Android shell.
///
/// The button deliberately keeps its interaction state local so it can be
/// reused in loading, disconnected, and ordinary action rows without a
/// separate controller.
class GlassButton extends StatefulWidget {
  const GlassButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.icon,
    this.primary = true,
    this.busy = false,
    this.onDark = false,
  });

  final String label;
  final VoidCallback? onPressed;
  final IconData? icon;
  final bool primary;
  final bool busy;
  final bool onDark;

  @override
  State<GlassButton> createState() => _GlassButtonState();
}

class _GlassButtonState extends State<GlassButton> {
  bool _pressed = false;

  bool get _enabled => widget.onPressed != null && !widget.busy;

  void _setPressed(bool value) {
    if (_pressed != value && mounted) setState(() => _pressed = value);
  }

  @override
  Widget build(BuildContext context) {
    final enabled = _enabled;
    final darkSurface = widget.onDark;
    final primary = widget.primary;
    final foreground = darkSurface
        ? const Color(0xff003d37)
        : primary
        ? Colors.white
        : const Color(0xff064c46);
    final radius = BorderRadius.circular(19);
    final colors = !enabled
        ? const [Color(0xc0cbdad7), Color(0xccadc6c0), Color(0xddccded9)]
        : darkSurface
        ? const [Color(0xf0eefffb), Color(0xcaa1f6df), Color(0xe5c5fff2)]
        : primary
        ? const [Color(0xef08756a), Color(0xf200564f), Color(0xf4007162)]
        : const [Color(0xafffffff), Color(0x2a43b99c), Color(0xade3fff7)];
    final textColor = enabled ? foreground : const Color(0xff47645f);
    final child = AnimatedScale(
      scale: _pressed && enabled ? 0.975 : 1,
      duration: const Duration(milliseconds: 110),
      curve: Curves.easeOutCubic,
      child: Container(
        width: double.infinity,
        constraints: const BoxConstraints(minHeight: 52),
        decoration: BoxDecoration(
          borderRadius: radius,
          boxShadow: [
            BoxShadow(
              color: const Color(0xff003d37).withValues(
                alpha: !enabled
                    ? 0.03
                    : primary
                    ? 0.17
                    : 0.07,
              ),
              blurRadius: 14,
              offset: const Offset(0, 6),
            ),
          ],
        ),
        child: ClipRRect(
          borderRadius: radius,
          child: BackdropFilter(
            filter: ImageFilter.blur(sigmaX: 14, sigmaY: 14),
            child: DecoratedBox(
              decoration: BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                  colors: colors,
                ),
                borderRadius: radius,
                border: Border.all(
                  color: enabled && !primary
                      ? const Color(0x5558ac99)
                      : Colors.white54,
                ),
              ),
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 210),
                curve: Curves.easeOut,
                decoration: BoxDecoration(
                  borderRadius: radius,
                  gradient: LinearGradient(
                    begin: _pressed ? Alignment.topRight : Alignment.topLeft,
                    end: _pressed
                        ? Alignment.bottomLeft
                        : Alignment.bottomRight,
                    colors: const [
                      Color(0x72ffffff),
                      Color(0x0bffffff),
                      Color(0x00ffffff),
                      Color(0x40ffffff),
                    ],
                    stops: const [0, .23, .76, 1],
                  ),
                ),
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    borderRadius: radius,
                    gradient: const LinearGradient(
                      begin: Alignment.topCenter,
                      end: Alignment.bottomCenter,
                      colors: [
                        Color(0xadffffff),
                        Color(0x16ffffff),
                        Color(0x00ffffff),
                        Color(0x07003531),
                        Color(0x50ffffff),
                      ],
                      stops: [0, .09, .4, .85, 1],
                    ),
                  ),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(
                      vertical: 10,
                      horizontal: 14,
                    ),
                    child: Center(
                      heightFactor: 1,
                      child: widget.busy
                          ? SizedBox.square(
                              dimension: 19,
                              child: CircularProgressIndicator(
                                strokeWidth: 2.2,
                                color: textColor,
                              ),
                            )
                          : Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                if (widget.icon != null) ...[
                                  Icon(widget.icon, size: 21, color: textColor),
                                  const SizedBox(width: 8),
                                ],
                                Flexible(
                                  child: Text(
                                    widget.label,
                                    textAlign: TextAlign.center,
                                    style: TextStyle(
                                      color: textColor,
                                      fontSize: 16,
                                      fontWeight: FontWeight.w700,
                                      letterSpacing: .3,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );

    return Semantics(
      button: true,
      excludeSemantics: true,
      label: widget.label,
      enabled: enabled,
      onTap: enabled ? widget.onPressed : null,
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: enabled ? widget.onPressed : null,
        onTapDown: enabled ? (_) => _setPressed(true) : null,
        onTapUp: enabled ? (_) => _setPressed(false) : null,
        onTapCancel: enabled ? () => _setPressed(false) : null,
        child: child,
      ),
    );
  }
}
