import '@fontsource-variable/bricolage-grotesque'
import '@fontsource-variable/source-sans-3'
import { useCallback, useState } from 'react'
import { createRoot } from 'react-dom/client'
import '../base.css'
import { Chat } from './Chat'
import { Enquiry } from './Enquiry'
import { Join } from './Join'
import './public.css'

const KEY = 'educrm-chat' // Kept until the tab closes, so reloading the page keeps the chat.

function Home() {
  const [token, setToken] = useState(() => sessionStorage.getItem(KEY) ?? '')
  const forget = useCallback(() => {
    sessionStorage.removeItem(KEY)
    setToken('')
  }, [])
  if (token) return <Chat token={token} onGone={forget} />
  return (
    <Enquiry
      onSent={(chat) => {
        sessionStorage.setItem(KEY, chat)
        setToken(chat)
      }}
    />
  )
}

createRoot(document.getElementById('root')!).render(location.pathname === '/call' ? <Join /> : <Home />)
