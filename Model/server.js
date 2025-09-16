const express = require("express");
const mysql = require("mysql2");
const bcrypt = require('bcryptjs');
const jwt = require('jsonwebtoken');
const multer = require('multer');
const { spawn } = require('child_process');
const cors = require('cors');
const { PythonShell } = require('python-shell');
const path = require('path');
const axios = require('axios'); // Added axios for external requests
const fs = require('fs');

const app = express();
const upload = multer({ dest: 'uploads/' });
const PORT = 5000;
app.use(express.json());
app.use(cors())
// MySQL connection setup
const db = mysql.createConnection({
  host: 'localhost',
  user: 'root',
  password: 'password',
  database: 'aidamigo'
});

db.connect(err => {
  if (err) {
    console.error('Database connection failed:', err);
  } else {
    console.log('Connected to MySQL');
  }
});

// Route for user login
app.post('/login', (req, res) => {
  const { email, password } = req.body;

  db.query('SELECT * FROM users WHERE email = ?', [email], async (err, result) => {
    if (result.length === 0) {
      return res.status(400).json({ message: 'User not found' });
    }

    const user = result[0];
    const isMatch = await bcrypt.compare(password, user.password);
    if (!isMatch) return res.status(400).json({ message: 'Incorrect password' });

    // Generate JWT Token
    const token = jwt.sign({ id: user.id }, 'your_secret_key', { expiresIn: '1h' });

    // Include userId in the response
    res.json({
      message: 'Login successful',
      token,
      userId: user.id, // Add userId to the response
    });
  });
});

//Route for signup
app.post('/signup', async (req, res) => {
  try {
    const { name,email, password } = req.body;
    
    // Validate input
    if (!email || !password || !name) {
      return res.status(400).json({ error: 'Email and password are required' });
    }

    // Check if user exists
    db.query('SELECT * FROM users WHERE email = ?', [email], async (err, results) => {
      if (err) {
        console.error('Database error:', err);
        return res.status(500).json({ error: 'Database error' });
      }

      if (results.length > 0) {
        return res.status(400).json({ error: 'User already exists' });
      }

      // Hash password and create user
      const hashedPassword = await bcrypt.hash(password, 10);
      db.query(
        'INSERT INTO users (name,email, password) VALUES (?,?, ?)',
        [name,email, hashedPassword],
        (err, results) => {
          if (err) {
            console.error('Database error:', err);
            return res.status(500).json({ error: 'Failed to create user' });
          }
          
          res.status(201).json({ 
            message: 'User created successfully',
            userId: results.insertId 
          });
        }
      );
    });
  } catch (error) {
    console.error('Signup error:', error);
    res.status(500).json({ error: 'Server error during signup' });
  }
});

// Route for image upload and prediction
app.post('/predict', upload.single('image'), async (req, res) => {
  if (!req.file) {
    return res.status(400).json({ error: 'No image file provided' });
  }

  const imagePath = path.join(__dirname, req.file.path);
  console.log('Processing image:', imagePath);

  const options = {
    mode: 'text',
    pythonOptions: ['-u'],
    scriptPath: __dirname,
    args: [imagePath],
    encoding: 'utf8',
    pythonPath: 'python' // or 'python3' depending on your system
  };

  try {
    const result = await new Promise((resolve, reject) => {
      let outputBuffer = '';
      let errorBuffer = '';

      const pyshell = new PythonShell('predict.py', options);

      pyshell.on('message', (message) => {
        console.log('Python Message:', message);
        outputBuffer += message;
      });

      pyshell.on('stderr', (stderr) => {
        console.error(' Python Error:', stderr);
        errorBuffer += stderr;
      });

      pyshell.end((err) => {
        if (err) {
          console.error('PythonShell Error:', err);
          return reject(new Error(`Python execution failed: ${err.message}`));
        }

        // Check for explicit ERROR prefix from Python
        if (outputBuffer.startsWith('ERROR:')) {
          return reject(new Error(outputBuffer.substring(6).trim()));
        }

        try {
          const jsonStart = outputBuffer.indexOf('{');
          const jsonEnd = outputBuffer.lastIndexOf('}') + 1;
          
          if (jsonStart === -1 || jsonEnd === 0) {
            throw new Error('No JSON output found');
          }

          const jsonStr = outputBuffer.slice(jsonStart, jsonEnd);
          console.log(' Extracted JSON:', jsonStr);
          
          const result = JSON.parse(jsonStr);
          resolve(result);
        } catch (parseError) {
          console.error('Parse Error:', {
            output: outputBuffer,
            error: parseError
          });
          reject(new Error(`Failed to parse output: ${parseError.message}`));
        }
      });
    });

    // Cleanup image file
    try {
      await fs.promises.unlink(imagePath);
      console.log('Successfully deleted temporary image');
    } catch (cleanupError) {
      console.error('Image cleanup failed:', cleanupError);
    }

    return res.json({
      success: true,
      ...result,
      processedAt: new Date().toISOString()
    });

  } catch (error) {
    // Attempt cleanup even on error
    try {
      if (fs.existsSync(imagePath)) {
        await fs.promises.unlink(imagePath);
      }
    } catch (cleanupError) {
      console.error('Failed to cleanup on error:', cleanupError);
    }

    return res.status(500).json({
      error: 'Prediction failed',
      details: error.message,
      suggestion: 'Check server logs for complete error'
    });
  }
});

//Route to get profile data
app.get('/profile', (req, res) => {
  try {
    const { name } = req.query;

    if (!name) {
      return res.status(400).json({ error: "Name parameter is required" });
    }

    //console.log("Profile request for:", name);

    // Fetch all users and manually find the matching one (ignoring case and spaces)
    db.query(
      'SELECT id, name, email FROM users',
      (err, results) => {
        if (err) {
          console.error("Database error:", err);
          return res.status(500).json({ error: "Database query failed" });
        }

        //console.log("All users in database:", results);

        // Clean matching: trim spaces, ignore case
        const user = results.find(u => 
          u.name.trim().toLowerCase() === name.trim().toLowerCase()
        );

        if (!user) {
          return res.status(404).json({ error: "User not found" });
        }

        res.json({
          name: user.name,
          email: user.email
        });
      }
    );

  } catch (error) {
    console.error("Profile error:", error);
    res.status(500).json({ error: "Internal server error" });
  }
});

app.post('/api/analyze', upload.single('image'), async (req, res) => {
  try {
    if (!req.file) {
      return res.status(400).json({ error: 'No image uploaded' });
    }

    const userId = req.body.userId;
    if (!userId) {
      return res.status(400).json({ error: 'User ID is required' });
    }

    const imagePath = req.file.path;

    // === Run predict.py ===
    const woundType = await new Promise((resolve, reject) => {
      const predictProcess = spawn('python', [path.join(__dirname, 'predict.py'), imagePath]);

      let output = '';
      predictProcess.stdout.on('data', (data) => (output += data.toString()));
      predictProcess.stderr.on('data', (data) => console.error('predict.py stderr:', data.toString()));

      predictProcess.on('close', (code) => {
        if (code !== 0) return reject('predict.py failed');

        const match = output.match(/{[\s\S]*?}/);
        if (!match) return reject('No valid JSON from predict.py');

        try {
          const parsed = JSON.parse(match[0]);
          resolve(parsed.woundType || 'Unknown');
        } catch (err) {
          reject('Error parsing predict.py output: ' + err);
        }
      });
    });

    // === Run healing.py ===
    const healingResult = await new Promise((resolve, reject) => {
      const healProcess = spawn('python', [path.join(__dirname, 'healing.py'), imagePath]);

      let output = '';
      healProcess.stdout.on('data', (data) => (output += data.toString()));
      healProcess.stderr.on('data', (data) => {
        const msg = data.toString();
        if (!msg.includes("RankWarning")) console.error('healing.py stderr:', msg);
      });

      healProcess.on('close', (code) => {
        if (code !== 0) return reject('healing.py failed');

        const match = output.match(/{[\s\S]*?}/);
        if (!match) return reject('No valid JSON from healing.py');

        try {
          const parsed = JSON.parse(match[0]);
          resolve(parsed);
        } catch (err) {
          reject('Error parsing healing.py output: ' + err);
        }
      });
    });

    // === Insert into DB (no graph) ===
    db.query(
      'INSERT INTO Wounds (user_id, pwat, tth) VALUES (?, ?, ?)',
      [userId, healingResult.pwat_score, healingResult.time_to_heal],
      (err, dbResult) => {
        if (err) {
          console.error('MySQL error:', err);
          return res.status(500).json({ error: 'Database insert failed' });
        }

        res.json({
          woundId: dbResult.insertId,
          woundType,
          pwatScore: healingResult.pwat_score,
          timeToHeal: healingResult.time_to_heal
        });
      }
    );

  } catch (error) {
    console.error('Unexpected error:', error);
    res.status(500).json({ error: error.toString() });
  }
});

// Get all wounds
app.get('/api/wounds', (req, res) => {
  db.query(
    `SELECT wound_id AS id, pwat AS pwatScore, tth AS timeToHeal FROM wounds ORDER BY wound_id DESC`,
    (err, results) => {
      if (err) {
        console.error('Database error:', err);
        return res.status(500).json({ error: 'Failed to fetch wounds' });
      }

      const formatted = results.map(wound => ({
        id: wound.id,
        pwatScore: wound.pwatScore,
        timeToHeal: wound.timeToHeal,
      }));

      res.json(formatted);
    }
  );
});

// Get wound healing graph - with better error handling
app.get('/api/graph', (req, res) => {
  const woundId = req.query.wound_id;
  
  if (!woundId) {
    return res.status(400).json({ error: 'Wound ID is required' });
  }
  
  console.log(`[${new Date().toISOString()}] Received graph request for wound_id=${woundId}`);
  
  // Create a unique filename for this graph
  const outputFilename = `wound_graph_${woundId}_${Date.now()}.png`;
  const outputPath = path.join(__dirname, 'temp_graphs', outputFilename);
  
  // Ensure temp directory exists
  if (!fs.existsSync(path.join(__dirname, 'temp_graphs'))) {
    fs.mkdirSync(path.join(__dirname, 'temp_graphs'), { recursive: true });
  }
  
  // Try directly executing Python using child_process instead of PythonShell
  console.log(`[${new Date().toISOString()}] Starting Python process with spawn for wound_id=${woundId}`);
  
  const pythonProcess = spawn('python', [
    path.join(__dirname, 'graph.py'), 
    woundId, 
    outputPath
  ]);
  
  let pythonOutput = '';
  let pythonError = '';
  
  pythonProcess.stdout.on('data', (data) => {
    const output = data.toString();
    pythonOutput += output;
    console.log(`[Python stdout] ${output.trim()}`);
  });
  
  pythonProcess.stderr.on('data', (data) => {
    const error = data.toString();
    pythonError += error;
    console.error(`[Python stderr] ${error.trim()}`);
  });
  
  pythonProcess.on('close', (code) => {
    console.log(`[${new Date().toISOString()}] Python process exited with code ${code}`);
    
    if (code !== 0) {
      console.error(`Python process failed with code ${code}`);
      return res.status(500).json({ 
        error: 'Failed to generate graph', 
        details: pythonError || 'Python process exited with non-zero code',
        output: pythonOutput
      });
    }
    
    // Check if the file was created
    if (fs.existsSync(outputPath)) {
      console.log(`[${new Date().toISOString()}] Found output file at ${outputPath}`);
      
      // Send the file
      res.sendFile(path.resolve(outputPath), (err) => {
        if (err) {
          console.error(`[${new Date().toISOString()}] Error sending file:`, err);
          return res.status(500).json({ error: 'Failed to send graph' });
        }
        
        // Cleanup after sending (with delay to ensure file is fully sent)
        setTimeout(() => {
          try {
            fs.unlinkSync(outputPath);
            console.log(`[${new Date().toISOString()}] Deleted temporary graph file`);
          } catch (err) {
            console.error(`[${new Date().toISOString()}] Failed to delete temporary graph file:`, err);
          }
        }, 1000);
      });
    } else {
      console.error(`[${new Date().toISOString()}] Output file not found at ${outputPath}`);
      
      // Try to parse JSON from the output
      let healingInfo = {};
      try {
        const jsonMatch = pythonOutput.match(/{.*}/s);
        if (jsonMatch) {
          healingInfo = JSON.parse(jsonMatch[0]);
        }
      } catch (err) {
        console.error(`[${new Date().toISOString()}] Error parsing Python JSON output:`, err);
      }
      
      res.status(404).json({ 
        error: 'Graph file not generated', 
        pythonOutput: pythonOutput,
        pythonError: pythonError,
        ...healingInfo
      });
    }
  });
});

// Starting the Express server
app.listen(PORT, () => {
  console.log(`App listening on port ${PORT}`);
});

