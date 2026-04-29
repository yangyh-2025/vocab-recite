import { Routes, Route, Link, useLocation } from 'react-router-dom'
import { Layout, Menu } from 'antd'
import {
  BookOutlined,
  HistoryOutlined,
  SettingOutlined,
} from '@ant-design/icons'
import Home from './pages/Home'
import ArticleView from './pages/ArticleView'
import History from './pages/History'
import Settings from './pages/Settings'

const { Header, Content } = Layout

const menuItems = [
  { key: '/', icon: <BookOutlined />, label: <Link to="/">单词库</Link> },
  { key: '/history', icon: <HistoryOutlined />, label: <Link to="/history">历史记录</Link> },
  { key: '/settings', icon: <SettingOutlined />, label: <Link to="/settings">设置</Link> },
]

function App() {
  const location = useLocation()

  return (
    <Layout className="min-h-screen">
      <Header className="flex items-center bg-white shadow-sm px-6">
        <div className="text-xl font-bold mr-8 text-gray-800">Vocab Recite</div>
        <Menu
          mode="horizontal"
          selectedKeys={[location.pathname]}
          items={menuItems}
          className="flex-1 border-b-0"
        />
      </Header>
      <Content className="p-6 max-w-6xl mx-auto w-full">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/article/:id" element={<ArticleView />} />
          <Route path="/history" element={<History />} />
          <Route path="/settings" element={<Settings />} />
        </Routes>
      </Content>
    </Layout>
  )
}

export default App
