const { spawn } = require('child_process');
const path = require('path');
const fs = require('fs');

// Ensure test output directory exists
const outputDir = path.join(__dirname, 'test_output');
if (!fs.existsSync(outputDir)) {
  fs.mkdirSync(outputDir, { recursive: true });
}

// Test parameters
const woundId = 1;
const outputPath = path.join(outputDir, `direct_test_${woundId}_${Date.now()}.png`);

console.log('Starting direct Python execution test...');
console.log(`Testing with wound_id=${woundId}`);
console.log(`Output will be saved to: ${outputPath}`);

// Run Python script directly
const pythonProcess = spawn('python', [
  path.join(__dirname, 'healing.py'),
  woundId,
  outputPath
]);

// Capture output
pythonProcess.stdout.on('data', (data) => {
  console.log(`Python stdout: ${data.toString().trim()}`);
});

pythonProcess.stderr.on('data', (data) => {
  console.error(`Python stderr: ${data.toString().trim()}`);
});

// Handle process completion
pythonProcess.on('close', (code) => {
  console.log(`Python process exited with code ${code}`);

  if (code === 0) {
    console.log('Test successful!');
    
    if (fs.existsSync(outputPath)) {
      console.log(`Output file was created successfully at: ${outputPath}`);
      console.log('Open this file to view the generated graph.');
    } else {
      console.error('ERROR: Output file was not created!');
    }
  } else {
    console.error('Test failed - Python script exited with an error.');
  }
});
