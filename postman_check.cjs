const fs = require("node:fs");
const newman = require("./.run/newman/node_modules/newman");
const collection = require("./courses.postman_collection.json");
const password = process.env.LAB52_DEMO;
delete process.env.LAB52_DEMO;
if (!password || collection.variable.find(v=>v.key==="base").value!=="https://127.0.0.1:5052")
  throw Error("Local demo configuration expected");
newman.run({
  collection, envVar: [{key:"demoPassword",value:password}],
  insecure: true, // only for this run against the self-signed loopback server
  ignoreRedirects: true, timeoutRequest: 10000, reporters: []
}, (err, summary) => {
  if (err) {console.error("Newman could not run");process.exitCode=1;return;}
  const executions = summary.run.executions.map(e=>({
    name:e.item.name, status:e.response?.code || 0,
    checks:(e.assertions || []).map(a=>({name:a.assertion,ok:!a.error}))
  }));
  const failures = summary.run.failures.length;
  const passed = executions.filter(e=>e.checks.length && e.checks.every(a=>a.ok)).length;
  fs.writeFileSync("logs/postman.json",JSON.stringify({passed,failures,executions},null,2));
  console.log("Newman:",passed,"/",collection.item.length,"Failures:",failures);
  if (failures || passed!==collection.item.length) process.exitCode=1;
});
