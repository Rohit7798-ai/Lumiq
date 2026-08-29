---
name: Lumiq Intelligence
colors:
  surface: '#121411'
  surface-dim: '#121411'
  surface-bright: '#383a36'
  surface-container-lowest: '#0d0f0c'
  surface-container-low: '#1a1c19'
  surface-container: '#1e201d'
  surface-container-high: '#292a27'
  surface-container-highest: '#343531'
  on-surface: '#e3e3dd'
  on-surface-variant: '#c3c8bc'
  inverse-surface: '#e3e3dd'
  inverse-on-surface: '#2f312d'
  outline: '#8d9287'
  outline-variant: '#43483f'
  surface-tint: '#afd09f'
  primary: '#badba9'
  on-primary: '#1c3713'
  primary-container: '#9fbf8f'
  on-primary-container: '#334e28'
  inverse-primary: '#49663e'
  secondary: '#e3c283'
  on-secondary: '#402d00'
  secondary-container: '#5c4612'
  on-secondary-container: '#d4b476'
  tertiary: '#ffc0db'
  on-tertiary: '#4c2238'
  tertiary-container: '#e1a5bf'
  on-tertiary-container: '#66394f'
  error: '#ffb4ab'
  on-error: '#690005'
  error-container: '#93000a'
  on-error-container: '#ffdad6'
  primary-fixed: '#cbecb9'
  primary-fixed-dim: '#afd09f'
  on-primary-fixed: '#072102'
  on-primary-fixed-variant: '#324e28'
  secondary-fixed: '#ffdea1'
  secondary-fixed-dim: '#e3c283'
  on-secondary-fixed: '#261900'
  on-secondary-fixed-variant: '#5a4310'
  tertiary-fixed: '#ffd8e7'
  tertiary-fixed-dim: '#f3b5d0'
  on-tertiary-fixed: '#330e22'
  on-tertiary-fixed-variant: '#66384e'
  background: '#121411'
  on-background: '#e3e3dd'
  surface-variant: '#343531'
typography:
  display-lg:
    fontFamily: Inter
    fontSize: 48px
    fontWeight: '600'
    lineHeight: 56px
    letterSpacing: -0.02em
  headline-lg:
    fontFamily: Inter
    fontSize: 32px
    fontWeight: '600'
    lineHeight: 40px
    letterSpacing: -0.01em
  headline-md:
    fontFamily: Inter
    fontSize: 24px
    fontWeight: '500'
    lineHeight: 32px
    letterSpacing: -0.01em
  body-lg:
    fontFamily: Inter
    fontSize: 18px
    fontWeight: '400'
    lineHeight: 28px
  body-md:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '400'
    lineHeight: 24px
  body-sm:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 20px
  label-md:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '500'
    lineHeight: 16px
    letterSpacing: 0.05em
  code-md:
    fontFamily: JetBrains Mono
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 20px
rounded:
  sm: 0.25rem
  DEFAULT: 0.5rem
  md: 0.75rem
  lg: 1rem
  xl: 1.5rem
  full: 9999px
spacing:
  unit: 4px
  gutter: 16px
  margin-page: 32px
  container-max: 1440px
  stack-sm: 8px
  stack-md: 16px
  stack-lg: 24px
---

## Brand & Style
The design system embodies a sophisticated, restrained "Analytical Command Center" aesthetic. It is tailored for high-stakes enterprise intelligence, where clarity and focus are paramount. The personality is authoritative yet calm, avoiding the frenetic energy of consumer AI in favor of a precision-tool feel.

The style is a blend of **Minimalism** and **Modern Corporate**, utilizing a "Dark Analytical" foundation. It prioritizes information density and structural integrity, drawing inspiration from high-performance developer tools. Visual interest is generated through subtle glassmorphism and rigorous grid alignment rather than decorative elements. Every visual choice must reinforce the feeling of a premium, quiet workspace for deep cognitive work.

## Colors
The palette is rooted in a deep charcoal foundation, strictly avoiding any blue or violet undertones to maintain a warm, organic, and professional atmosphere. 

- **Foundation:** The primary background is nearly black but retains a warm organic tint. Surfaces stack using increasing luminance to denote depth.
- **Accents:** Muted green is used for primary actions and "active" states, symbolizing growth and clarity. Restrained amber is reserved for secondary highlights, warnings, or specialized data points.
- **Typography:** Text uses a warm white to reduce eye strain and a series of desaturated grays for hierarchy.
- **Constraint:** There is a strict prohibition on the use of blue, purple, or indigo. All gradients must remain within the monochromatic charcoal range or transition into the specified accent colors.

## Typography
The typography system is built for legibility in data-dense environments. **Inter** serves as the primary typeface for all UI elements, chosen for its neutral, systematic clarity. **JetBrains Mono** is utilized for code blocks, raw data strings, and technical metadata to differentiate human-readable content from machine-generated output.

- **Headlines:** Use tighter letter-spacing and medium weights to maintain a professional, sharp appearance.
- **Labels:** Small labels and captions should use medium weights with slight tracking (letter-spacing) to ensure readability at small scales against dark backgrounds.
- **Code:** Always rendered in JetBrains Mono to reinforce the "Intelligence/Analytical" nature of the platform.

## Layout & Spacing
The layout follows a **Desktop-First** philosophy, emphasizing horizontal density and efficient use of screen real estate. The workspace is organized around a strong 12-column grid with a high degree of modularity.

- **Grid:** Content is housed in a fluid-width container that caps at 1440px for optimal readability.
- **Information Density:** Use compact spacing (8px–16px) for sidebars and toolbars, while allowing larger margins (32px+) for primary canvas areas.
- **Panels:** Use a "Stacked Panel" approach where auxiliary controls are docked to the right or left, maximizing the central analytical view.
- **Responsive:** On smaller screens, panels collapse into drawers, and horizontal layouts reflow into a singular vertical stack, maintaining a minimum side margin of 16px.

## Elevation & Depth
Depth is communicated through **Tonal Layers** and **Low-Contrast Outlines** rather than heavy shadows.

- **Layering:** The primary background (#0D0F0E) sits at the lowest level. Active work surfaces and cards use #1B1E1C. 
- **Borders:** Surfaces are defined by 1px solid borders using a slightly lighter value than the surface color itself (e.g., #262A27). This creates a "Ghost Border" effect that feels precise.
- **Glassmorphism:** Use subtle backdrop blurs (12px–20px) for floating overlays, navigation bars, and modals. The fill should be semi-transparent versions of the background colors (opacity 70–80%).
- **Shadows:** Only used for floating modals or menus to separate them from the primary canvas. Shadows must be extra-diffused, black, and have a maximum opacity of 40%.

## Shapes
The shape language is a deliberate mix of soft and geometric forms to balance approachability with technical precision.

- **Cards & Panels:** Use a medium-large radius (14px) to frame content comfortably.
- **Interactive Elements:** All text-based buttons must be **Pill-shaped** (Full rounding). This provides a distinct visual signature for actions against the more rectangular layout.
- **Inputs:** Use a tighter 8px radius for form fields to maximize space and maintain a "tool" aesthetic.
- **Icons:** Icon-only buttons (like close buttons or tiny toggles) are strictly circular (50%).

## Components
- **Buttons:**
  - *Primary:* Pill-shaped, #9FBF8F background, dark text.
  - *Secondary:* Pill-shaped, ghost style with #262A27 border and warm white text.
  - *Icon-only:* Perfect circles with subtle hover backgrounds.
- **Inputs:** 8px radius, #171A18 background, 1px border. Focus state uses a 1px #9FBF8F border with no outer glow.
- **Cards:** 14px radius, #1B1E1C background, subtle 1px border. No shadows unless the card is draggable/interactive.
- **Chips/Badges:** Small, pill-shaped, using low-opacity versions of the accent colors (e.g., Green at 10% opacity) for categorization.
- **List Items:** Horizontal layout with thin Lucide-style icons. Hover states should use a subtle highlight of #1B1E1C.
- **Navigation:** Vertical sidebar on the left, using #121514. Active states indicated by a small vertical bar in #9FBF8F and bolded text.
- **Data Visualization:** Use the primary green and secondary amber as the main data series colors. Avoid bright, high-saturation charts.