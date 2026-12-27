import { ControlBar, GridLayout, LiveKitRoom, ParticipantTile, RoomAudioRenderer, useTracks } from '@livekit/components-react'
import '@livekit/components-styles'
import { Track } from 'livekit-client'
import { useState } from 'react'

export type Session = { url: string; token: string; kind: 'call' | 'video' }

/** Fills its parent. A voice call is the same room with the camera off. */
export default function CallRoom({ session, onLeave, leaveButton = true }: { session: Session; onLeave: () => void; leaveButton?: boolean }) {
  const [problem, setProblem] = useState('')
  return (
    <div className="call">
      <p>Media via LiveKit Cloud</p>
      {problem && (
        <p className="blocked" role="alert">
          {problem}
        </p>
      )}
      <LiveKitRoom
        token={session.token}
        serverUrl={session.url}
        video={session.kind === 'video'}
        audio
        data-lk-theme="default"
        onDisconnected={onLeave}
        onError={(e) => setProblem(`The call has a problem: ${e.message}`)}
        onMediaDeviceFailure={() => setProblem('This browser could not use the camera or microphone. Allow them in the address bar and try again.')}
      >
        <Tiles kind={session.kind} leave={leaveButton} />
      </LiveKitRoom>
    </div>
  )
}

function Tiles({ kind, leave }: { kind: Session['kind']; leave: boolean }) {
  const tracks = useTracks([{ source: Track.Source.Camera, withPlaceholder: true }], { onlySubscribed: false })
  return (
    <>
      <GridLayout tracks={tracks}>
        <ParticipantTile />
      </GridLayout>
      <RoomAudioRenderer />
      {/* No chat here: it would skip redaction and the timeline. */}
      <ControlBar controls={{ camera: kind === 'video', leave, chat: false, screenShare: false, settings: false }} />
    </>
  )
}
