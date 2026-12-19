let models
onmessage=async({data})=>{
 if(data.init){
 try{
 const {FilesetResolver,FaceLandmarker,PoseLandmarker,HandLandmarker}=await import('./vision/vision_bundle.mjs')
 const files=await FilesetResolver.forVisionTasks('/static/vision/wasm')
 models=await Promise.all([FaceLandmarker,PoseLandmarker,HandLandmarker].map((model,n)=>model.createFromOptions(files,{
 baseOptions:{modelAssetPath:'/static/vision/'+['face','pose','hand'][n]+'.task'},runningMode:'VIDEO',
 ...[{numFaces:2,outputFaceBlendshapes:true},{numPoses:1},{numHands:2}][n]
 })))
 postMessage({ready:true})
 }catch(err){console.error("Vision initialization failed",err.message);postMessage({error:true})}
 return
 }
 const {frame,time}=data
 try{
 const face=models[0].detectForVideo(frame,time)
 const one=face.faceLandmarks.length===1
 const pose=one?models[1].detectForVideo(frame,time).landmarks[0]:null
 const hand=one&&models[2].detectForVideo(frame,time).landmarks.length>0
 const brow=one&&face.faceBlendshapes[0]?.categories.find(c=>c.categoryName==='browInnerUp')?.score>.42
 const nose=one?face.faceLandmarks[0][1].x:null
 const shoulders=pose&&pose[11].visibility>.6&&pose[12].visibility>.6?(pose[11].x+pose[12].x)/2:null
 postMessage({one,hand,brow,nose,shoulders,time})
 }catch(err){console.error("Vision processing failed",err.message);postMessage({error:true})}finally{frame.close()}
}
