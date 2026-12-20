import Speech
import Foundation
let r = SFSpeechRecognizer(locale: Locale(identifier:"ja-JP"))!
guard r.supportsOnDeviceRecognition else { print("offline_unsupported"); exit(2) }
let q=SFSpeechURLRecognitionRequest(url: URL(fileURLWithPath:CommandLine.arguments[1]))
q.requiresOnDeviceRecognition=true
let task=r.recognitionTask(with:q) { result,error in
 if let x=result, x.isFinal { print(x.bestTranscription.formattedString); exit(0) }
 if let error=error { print(error); exit(3) }
}
DispatchQueue.main.asyncAfter(deadline:.now()+25) { print("offline_timeout"); exit(4) }
dispatchMain()
