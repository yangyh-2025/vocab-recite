import type { ThemeConfig } from 'antd'

// Apple 风格设计 Token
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

// Ant Design ConfigProvider 主题配置
export const antdTheme: ThemeConfig = {
  token: {
    colorPrimary: appleTokens.colorPrimary,
    colorSuccess: appleTokens.colorSuccess,
    colorWarning: appleTokens.colorWarning,
    colorError: appleTokens.colorError,
    colorInfo: appleTokens.colorInfo,
    colorBgBase: appleTokens.colorBgBase,
    colorBgContainer: appleTokens.colorBgContainer,
    colorBgElevated: appleTokens.colorBgElevated,
    colorBgLayout: appleTokens.colorBgLayout,
    colorTextBase: appleTokens.colorTextBase,
    colorText: appleTokens.colorText,
    colorTextSecondary: appleTokens.colorTextSecondary,
    colorTextTertiary: appleTokens.colorTextTertiary,
    colorBorder: appleTokens.colorBorder,
    colorBorderSecondary: appleTokens.colorBorderSecondary,
    borderRadius: appleTokens.borderRadius,
    borderRadiusLG: appleTokens.borderRadiusLG,
    borderRadiusSM: appleTokens.borderRadiusSM,
    borderRadiusXS: appleTokens.borderRadiusXS,
    fontFamily: appleTokens.fontFamily,
    fontSize: appleTokens.fontSize,
    boxShadow: appleTokens.boxShadow,
    boxShadowSecondary: appleTokens.boxShadowSecondary,
    boxShadowTertiary: appleTokens.boxShadowTertiary,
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
      boxShadow: appleTokens.boxShadowSecondary,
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
      defaultBg: '#F2F2F7',
      defaultColor: '#1D1D1F',
    },
    Table: {
      borderRadius: 16,
      headerBorderRadius: 12,
    },
    Collapse: {
      borderRadius: 16,
      headerBg: '#F9F9FB',
    },
    Slider: {
      borderRadius: 4,
      controlSize: 20,
      handleSize: 16,
      handleSizeHover: 20,
      railSize: 4,
    },
    Progress: {
      defaultColor: appleTokens.colorPrimary,
      colorSuccess: appleTokens.colorSuccess,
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

// CSS 变量导出（供 index.css 使用）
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
