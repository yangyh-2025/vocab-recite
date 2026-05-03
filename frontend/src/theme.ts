import type { ThemeConfig } from 'antd'
import { theme as antdAlgorithm } from 'antd'

// Apple 风格设计 Token（浅色）
export const appleTokens = {
  // 颜色
  colorPrimary: '#007AFF',
  colorSuccess: '#34C759',
  colorWarning: '#FF9500',
  colorError: '#FF3B30',
  colorInfo: '#007AFF',

  // 背景
  colorBgBase: '#FFFFFF',
  colorBgContainer: '#FFFFFF',
  colorBgElevated: '#FFFFFF',
  colorBgLayout: '#F5F5F7',

  // 文字
  colorTextBase: '#1D1D1F',
  colorText: '#1D1D1F',
  colorTextSecondary: '#86868B',
  colorTextTertiary: '#A1A1A6',

  // 边框
  colorBorder: '#E5E5EA',
  colorBorderSecondary: '#F2F2F7',

  // 圆角
  borderRadius: 12,
  borderRadiusLG: 16,
  borderRadiusSM: 8,
  borderRadiusXS: 4,

  // 字体
  fontFamily:
    "-apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif",
  fontSize: 15,

  // 阴影
  boxShadow:
    '0 1px 3px rgba(0, 0, 0, 0.04), 0 1px 2px rgba(0, 0, 0, 0.02)',
  boxShadowSecondary:
    '0 4px 20px rgba(0, 0, 0, 0.06), 0 1px 3px rgba(0, 0, 0, 0.03)',
  boxShadowTertiary:
    '0 8px 40px rgba(0, 0, 0, 0.08), 0 2px 8px rgba(0, 0, 0, 0.04)',
}

// Apple 风格设计 Token（深色，参考 iOS dark mode systemBackground 体系）
export const appleTokensDark = {
  // 品牌色与状态色与浅色保持一致
  colorPrimary: '#007AFF',
  colorSuccess: '#34C759',
  colorWarning: '#FF9500',
  colorError: '#FF3B30',
  colorInfo: '#007AFF',

  // 背景
  colorBgBase: '#000000',
  colorBgContainer: '#1C1C1E',
  colorBgElevated: '#2C2C2E',
  colorBgLayout: '#000000',

  // 文字
  colorTextBase: '#F5F5F7',
  colorText: '#F5F5F7',
  colorTextSecondary: '#98989D',
  colorTextTertiary: '#6E6E73',

  // 边框
  colorBorder: '#38383A',
  colorBorderSecondary: '#2C2C2E',

  // 圆角与浅色保持一致
  borderRadius: 12,
  borderRadiusLG: 16,
  borderRadiusSM: 8,
  borderRadiusXS: 4,

  // 字体保持一致
  fontFamily:
    "-apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif",
  fontSize: 15,

  // 阴影保持原有视觉强度
  boxShadow:
    '0 1px 3px rgba(0, 0, 0, 0.04), 0 1px 2px rgba(0, 0, 0, 0.02)',
  boxShadowSecondary:
    '0 4px 20px rgba(0, 0, 0, 0.06), 0 1px 3px rgba(0, 0, 0, 0.03)',
  boxShadowTertiary:
    '0 8px 40px rgba(0, 0, 0, 0.08), 0 2px 8px rgba(0, 0, 0, 0.04)',
}

// 根据 resolved 主题动态构造 Ant Design ConfigProvider 主题配置
export function buildAntdTheme(resolved: 'light' | 'dark'): ThemeConfig {
  const isDark = resolved === 'dark'
  const tokens = isDark ? appleTokensDark : appleTokens

  return {
    algorithm: isDark ? antdAlgorithm.darkAlgorithm : antdAlgorithm.defaultAlgorithm,
    token: {
      colorPrimary: tokens.colorPrimary,
      colorSuccess: tokens.colorSuccess,
      colorWarning: tokens.colorWarning,
      colorError: tokens.colorError,
      colorInfo: tokens.colorInfo,
      colorBgBase: tokens.colorBgBase,
      colorBgContainer: tokens.colorBgContainer,
      colorBgElevated: tokens.colorBgElevated,
      colorBgLayout: tokens.colorBgLayout,
      colorTextBase: tokens.colorTextBase,
      colorText: tokens.colorText,
      colorTextSecondary: tokens.colorTextSecondary,
      colorTextTertiary: tokens.colorTextTertiary,
      colorBorder: tokens.colorBorder,
      colorBorderSecondary: tokens.colorBorderSecondary,
      borderRadius: tokens.borderRadius,
      borderRadiusLG: tokens.borderRadiusLG,
      borderRadiusSM: tokens.borderRadiusSM,
      borderRadiusXS: tokens.borderRadiusXS,
      fontFamily: tokens.fontFamily,
      fontSize: tokens.fontSize,
      boxShadow: tokens.boxShadow,
      boxShadowSecondary: tokens.boxShadowSecondary,
      boxShadowTertiary: tokens.boxShadowTertiary,
      controlHeight: 40,
      controlHeightLG: 48,
      controlHeightSM: 32,
    },
    components: {
      Button: {
        borderRadius: 12,
        borderRadiusLG: 14,
        borderRadiusSM: 10,
        controlHeight: 40,
        controlHeightLG: 48,
        controlHeightSM: 32,
        paddingContentHorizontal: 20,
      },
      Card: {
        borderRadius: 16,
        borderRadiusLG: 20,
        boxShadow: tokens.boxShadowSecondary,
        colorBorderSecondary: 'transparent',
      },
      Input: {
        borderRadius: 12,
        borderRadiusLG: 14,
        controlHeight: 44,
        controlHeightLG: 52,
      },
      Select: {
        borderRadius: 12,
        controlHeight: 44,
      },
      Modal: {
        borderRadius: 20,
        borderRadiusLG: 24,
      },
      Tag: {
        borderRadius: 8,
        defaultBg: isDark ? '#2C2C2E' : '#F2F2F7',
        defaultColor: isDark ? '#F5F5F7' : '#1D1D1F',
      },
      Table: {
        borderRadius: 16,
        headerBorderRadius: 12,
      },
      Collapse: {
        borderRadius: 16,
        headerBg: isDark ? '#1C1C1E' : '#F9F9FB',
      },
      Slider: {
        borderRadius: 4,
        controlSize: 20,
        handleSize: 16,
        handleSizeHover: 20,
        railSize: 4,
      },
      Progress: {
        defaultColor: tokens.colorPrimary,
        colorSuccess: tokens.colorSuccess,
      },
      Menu: {
        borderRadius: 12,
        itemBorderRadius: 10,
        itemHeight: 40,
      },
      Drawer: {
        borderRadius: 20,
      },
      Pagination: {
        borderRadius: 10,
        itemSize: 36,
      },
    },
  }
}

// 兼容旧的命名导出，等价于浅色主题
export const antdTheme: ThemeConfig = buildAntdTheme('light')

// CSS 变量导出（已迁移到 index.css 直接定义，仅保留以兼容老引用）
// @deprecated CSS 变量现在直接在 index.css 的 :root 与 :root[data-theme="dark"] 中定义
export const cssVariables = {
  '--apple-blue': '#007AFF',
  '--apple-green': '#34C759',
  '--apple-orange': '#FF9500',
  '--apple-red': '#FF3B30',
  '--apple-gray': '#8E8E93',
  '--apple-light-gray': '#E5E5EA',
  '--apple-bg': '#F5F5F7',
  '--apple-card-bg': '#FFFFFF',
  '--apple-text': '#1D1D1F',
  '--apple-text-secondary': '#86868B',
  '--apple-text-tertiary': '#A1A1A6',
  '--apple-border': '#E5E5EA',
  '--apple-radius-sm': '8px',
  '--apple-radius': '12px',
  '--apple-radius-lg': '16px',
  '--apple-radius-xl': '20px',
  '--apple-shadow': '0 1px 3px rgba(0, 0, 0, 0.04), 0 1px 2px rgba(0, 0, 0, 0.02)',
  '--apple-shadow-md': '0 4px 20px rgba(0, 0, 0, 0.06), 0 1px 3px rgba(0, 0, 0, 0.03)',
  '--apple-shadow-lg': '0 8px 40px rgba(0, 0, 0, 0.08), 0 2px 8px rgba(0, 0, 0, 0.04)',
  '--apple-glass': 'rgba(255, 255, 255, 0.85)',
  '--apple-glass-blur': '20px',
  '--safe-top': 'env(safe-area-inset-top)',
  '--safe-bottom': 'env(safe-area-inset-bottom)',
  '--safe-left': 'env(safe-area-inset-left)',
  '--safe-right': 'env(safe-area-inset-right)',
}
