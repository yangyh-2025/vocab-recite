import { useState } from 'react'
import { Routes, Route, Link, useLocation } from 'react-router-dom'
import { Layout, Menu, Button, Drawer } from 'antd'
import {
  BookOutlined,
  HistoryOutlined,
  SettingOutlined,
  MenuOutlined,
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
  const [drawerOpen, setDrawerOpen] = useState(false)

  return (
    <Layout className="min-h-screen">
      <Header className="flex items-center bg-white shadow-sm px-4 md:px-6">
        <div className="text-lg md:text-xl font-bold mr-4 md:mr-8 text-gray-800 shrink-0">Vocab Recite</div>
        <div className="flex-1 hidden md:block">
          <Menu
            mode="horizontal"
            selectedKeys={[location.pathname]}
            items={menuItems}
            className="border-b-0"
          />
        </div>
        <Button
          type="text"
          icon={<MenuOutlined />}
          onClick={() => setDrawerOpen(true)}
          className="md:hidden ml-auto text-lg"
          size="large"
        />
      </Header>
      <Drawer
        title="菜单"
        placement="right"
        onClose={() => setDrawerOpen(false)}
        open={drawerOpen}
        width={200}
        bodyStyle={{ padding: 0 }}
      >
        <Menu
          mode="inline"
          selectedKeys={[location.pathname]}
          items={menuItems}
          onClick={() => setDrawerOpen(false)}
        />
      </Drawer>
      <Content className="p-4 md:p-6 mx-auto w-full max-w-full xl:max-w-6xl">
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
